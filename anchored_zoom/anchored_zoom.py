"""Opt-in pop zoom with a gaze-fixed point. 'Use standard zoom' rolls back."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import ctypes
import weakref
import math
import sys
import time

from talon import Context, Module, actions, canvas, cron, ctrl, noise, screen, settings, skia, ui

mod = Module()
mod.tag('samwho_anchor_open', desc='Anchored zoom lens is visible')
opened = Context()
ctx = Context()
ctx.matches = 'os: mac'
selected = enabled = False
view = None
refresh_job = None
last_click = 0.0
Rect = skia.Rect
# Quartz cursor hides are reference-counted. Release only our own hide so
# cancelling this lens doesn't unhide a cursor owned by another feature.
_cg=ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
for _fn in (_cg.CGDisplayHideCursor,_cg.CGDisplayShowCursor):
    _fn.argtypes=[ctypes.c_uint32]; _fn.restype=ctypes.c_int32
# Only one capture may be in flight, even if a lens is closed and reopened.
capture_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anchored-zoom-capture')


def native():
    return sys.modules['talon.plugins.eye_zoom_mouse']


def inside(r, p):
    return p is not None and r.x <= p[0] < r.x+r.width and r.y <= p[1] < r.y+r.height


def inverse(anchor, p, scale):
    return tuple(a+(v-a)/scale for a,v in zip(anchor,p))


def layout(bounds, anchor, width, height, scale):
    w,h = min(width*scale,bounds.width), min(height*scale,bounds.height)
    x = min(max(bounds.x, round(anchor[0]-w/2)),bounds.x+bounds.width-w)
    y = min(max(bounds.y, round(anchor[1]-h/2)),bounds.y+bounds.height-h)
    sx,sy = inverse(anchor,(x,y),scale)
    return Rect(x,y,w,h),Rect(sx,sy,w/scale,h/scale)


def gaze(bounds):
    # Native normalized gaze (not cursor coordinates). Never reuse a dropout,
    # mix frames across reconnects, or map an untested multi-screen layout.
    now=time.perf_counter(); plugin=native(); n=int(plugin.config.eye_avg)
    # EyeMouse stops updating its own history when stock zoom is disabled.
    # The built-in AlwaysOn listener keeps actual tracker frames in that state.
    source=sys.modules['talon.plugins.eye_mouse_2'].always_on.history
    hist=source[-max(1,min(60,n)):]; pts=[]
    for f in reversed(hist):
        if not f or not 0 <= now-f.ts <= (0.14 if not pts else .40): break
        if not any(e is not None and e.validity==0 for e in (f.left,f.right)): break
        xy=f.gaze
        if xy is None or not all(math.isfinite(v) and 0<=v<=1 for v in (xy.x,xy.y)): break
        if pts and f.tracker is not hist[-1].tracker: break
        pts.append((xy.x,xy.y))
    if not pts:return None
    return (min(bounds.x+bounds.width-1,bounds.x+bounds.width*sum(p[0] for p in pts)/len(pts)),
            min(bounds.y+bounds.height-1,bounds.y+bounds.height*sum(p[1] for p in pts)/len(pts)))


def smooth_aim(previous, aim, dt):
    if aim is None or previous is None or dt >= .14:
        return aim  # Don't animate through a dropout or a stalled render.
    dx,dy=aim[0]-previous[0],aim[1]-previous[1]
    # Calm small fixation movements; catch up faster on deliberate sweeps.
    tau=.045-.023*min(1.0,math.hypot(dx,dy)/70)
    weight=-math.expm1(-max(0.0,dt)/tau)
    return (previous[0]+weight*dx,previous[1]+weight*dy)


def focus():
    w=ui.active_window(); app=ui.active_app()
    return (app.pid,w.id) if app and w else None


class LiveFrames:
    """Pace capture independently of the UI; present the newest completed frame only."""
    def __init__(self,box,hz):
        self.stop_event=Event(); self.latest=deque(maxlen=1); self.error=None
        self.job=capture_pool.submit(self.pump,box,1/max(1,min(hz or 60,60)))

    def pump(self,box,period):
        # Hard limit also covers Talon reloading the module with a lens open.
        deadline=time.perf_counter()+12
        try:
            while not self.stop_event.is_set() and (start:=time.perf_counter())<deadline:
                img=screen.capture_rect(box,True)
                if self.stop_event.is_set():return
                self.latest.append((time.perf_counter(),img))
                self.stop_event.wait(max(0,start+period-time.perf_counter()))
        except Exception as exc:
            self.error=repr(exc)

    def close(self):
        self.stop_event.set(); self.job.cancel(); self.latest.clear()


class Lens:
    def __init__(self,s,anchor):
        self.bounds=s.rect.copy(); self.anchor=anchor; self.focus=focus(); self.display=s.name
        self.scale=max(1,settings.get('tracking.zoom_scale'))
        self.dst,self.src=layout(self.bounds,anchor,settings.get('tracking.zoom_width'),settings.get('tracking.zoom_height'),self.scale)
        # Capture an integer enclosing rect at native resolution, then crop in
        # image pixels (not display points) to preserve the exact fixed point.
        r=self.src; x,y=math.floor(r.x),math.floor(r.y)
        box=Rect(x,y,math.ceil(r.x+r.width)-x,math.ceil(r.y+r.height)-y)
        self.box=box; self.live=bool(settings.get('tracking.zoom_live'))
        self.stream=None; self.frame_count=1
        self.img=screen.capture_rect(box,retina=True)
        self.image_at=time.perf_counter()
        rx,ry=self.img.width/box.width,self.img.height/box.height
        self.crop=Rect((r.x-x)*rx,(r.y-y)*ry,r.width*rx,r.height*ry)
        self.point=anchor; self.drawn=False; self.opened=time.perf_counter()
        self.updated=self.opened; self.rendered=(None,0.0); self.last_hover=None
        self.cursor_release=None
        self.overlay=canvas.Canvas.from_screen(s)
        try:
            self.overlay.blocks_mouse=False
            self.overlay.allows_capture=False
            self.overlay.register('draw',self.draw)
            self.overlay.freeze()
            if self.live:self.stream=LiveFrames(self.box,s.refresh_rate)
        except Exception:
            self.overlay.close(); raise

    def update_image(self):
        if self.stream is None:return
        if self.stream.error:raise RuntimeError(self.stream.error)
        try: stamp,img=self.stream.latest.pop()
        except IndexError:return
        if (img.width,img.height)!=(self.img.width,self.img.height):
            raise RuntimeError('display scale changed')
        self.img=img; self.image_at=stamp; self.frame_count+=1

    def draw(self,c):
        c.paint.style=c.paint.Style.FILL; c.paint.color='ffffffff'
        c.draw_image_rect(self.img,self.crop,self.dst)
        c.paint.style=c.paint.Style.STROKE; c.paint.stroke_width=2; c.paint.color='5bd9ffff'
        c.draw_rect(self.dst.copy().inset(1))
        p=self.point
        if inside(self.dst,p):
            c.paint.stroke_width=4; c.paint.color='171717ff'; c.draw_circle(*p,8)
            c.paint.stroke_width=2; c.paint.color='ffffffff'; c.draw_circle(*p,8)
        self.rendered=(p if inside(self.dst,p) else None,time.perf_counter())
        self.drawn=True

    def displayed_target(self,aim):
        # Hover and click share the exact transform and freshness rules. The
        # overlay is click-through; move to the original pixel, not the ring.
        p,stamp=self.rendered; now=time.perf_counter()
        if not inside(self.dst,aim) or not 0 <= now-stamp <= .14:return None
        if self.live and now-self.image_at >= .5:return None
        return self.target(p)

    def release_cursor(self):
        if self.cursor_release is not None:
            self.cursor_release(); self.cursor_release=None

    def hover(self,aim):
        p=self.displayed_target(aim)
        if p is None or ctrl.mouse_buttons_down():
            self.release_cursor(); self.last_hover=None;return
        if self.cursor_release is None and _cg.CGDisplayHideCursor(0)==0:
            self.cursor_release=weakref.finalize(self,_cg.CGDisplayShowCursor,0)
        if p!=self.last_hover:
            ctrl.mouse_move(*p)
            self.last_hover=p

    def target(self,p):
        if not self.drawn or not inside(self.dst,p):return None
        x,y=inverse(self.anchor,p,self.scale)
        return (min(round(x),math.ceil(self.bounds.x+self.bounds.width)-1),
                min(round(y),math.ceil(self.bounds.y+self.bounds.height)-1))


def close_lens():
    global view,refresh_job
    v,view=view,None
    if refresh_job is not None:
        cron.cancel(refresh_job);refresh_job=None
    if v is not None:
        v.release_cursor()
        if v.stream is not None:v.stream.close()
        opened.tags=[];v.overlay.close()


def allowed():
    # If the Talon menu directly re-enabled the stock handler, yield to it.
    return selected and enabled and not native().zoom_mouse.enabled and not actions.tracking.control_enabled()


def same_context(v):
    ss=ui.screens()
    return (len(ss)==1 and ss[0].name==v.display and ss[0].rect==v.bounds
            and v.focus is not None and focus()==v.focus and time.perf_counter()-v.opened<12)


def refresh():
    v=view
    if v is None:return
    if not allowed() or not same_context(v):close_lens();return
    now=time.perf_counter()
    try:
        v.update_image()
    except Exception as exc:
        print(f'Anchored zoom: live capture failed; closing lens: {exc!r}')
        close_lens();return
    aim=gaze(v.bounds)
    v.point=smooth_aim(v.point,aim if inside(v.dst,aim) else None,now-v.updated)
    if v.point is None:v.rendered=(None,0.0)
    v.updated=now;v.overlay.freeze()
    if view is v:v.hover(aim)


def show(s,p):
    global view,refresh_job
    view=Lens(s,p);opened.tags=['user.samwho_anchor_open']
    refresh_job=cron.interval('16ms',refresh)


def finish(click):
    global last_click
    v=view
    try:
        p=None
        if v and allowed() and same_context(v):
            p=v.displayed_target(gaze(v.bounds))
    finally:
        close_lens()
    if p is None:return False
    ctrl.mouse_move(*p)
    if click:
        ctrl.mouse_click(button=0,pos=p);last_click=time.perf_counter()
    return True


def step():
    if not allowed():return
    if view is not None:
        if time.perf_counter()-view.opened>.12:finish(True)
        return
    if time.perf_counter()-last_click<.10:return
    ss=ui.screens()
    if len(ss)!=1:return
    p=gaze(ss[0].rect)
    if p is not None:show(ss[0],p)


def pop(_):
    if allowed():step()


@ctx.action_class('tracking')
class Tracking:
    def control_zoom_enabled() -> bool:
        return (enabled or native().zoom_mouse.enabled) if selected else actions.next()

    def control_zoom_toggle(state: bool | None = None):
        global enabled
        if not selected:return actions.next(state)
        want=not (enabled or native().zoom_mouse.enabled) if state is None else state
        if native().zoom_mouse.enabled:actions.next(False)
        enabled=want
        if not want:close_lens()

    def zoom():
        if selected and not native().zoom_mouse.enabled:step()
        else:actions.next()

    def zoom_cancel():
        if view is not None:
            # Community 'touch/righty' moves then clicks after this action.
            if not finish(False):raise RuntimeError('Zoom cancelled: no fresh in-lens target')
        else:actions.next()


@mod.action_class
class Actions:
    def samwho_anchored_zoom(use: bool):
        """Switch pop ownership for this trial; preserve existing sleep/track toggles."""
        global selected,enabled
        close_lens()
        if use:
            native().config.eye_avg=10
            if not selected:
                was_on=actions.tracking.control_zoom_enabled()
                actions.tracking.control_zoom_toggle(False)
                enabled=was_on;selected=True
        elif selected:
            was_on=enabled or native().zoom_mouse.enabled
            selected=enabled=False
            actions.tracking.control_zoom_toggle(was_on)

    def samwho_anchored_cancel():
        """Dismiss the lens without moving or clicking."""
        close_lens()


noise.register('pop',pop)
ui.register('screen_change',lambda *_:close_lens())
