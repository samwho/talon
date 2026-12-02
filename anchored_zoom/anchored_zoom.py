"""Gaze-fixed pop zoom. 'Use standard zoom' switches back to Talon's lens."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import ctypes
import weakref
import math
from pathlib import Path
import plistlib
import sys
import time

from talon import Context, Module, actions, app, canvas, cron, ctrl, noise, screen, settings, skia, storage, ui
from talon.scripting import rctx

mod = Module()
mod.tag('samwho_anchor_open', desc='Anchored zoom lens is visible')
opened = Context()
ctx = Context()
ctx.matches = 'os: mac'
selected = enabled = False
view = None
refresh_job = None
TRANSITION = .090
FOCUS_TIMEOUT = .5
ENGINE_KEY = 'user.samwho.zoom_engine'
last_click = 0.0
Rect = skia.Rect
# Quartz cursor hides are reference-counted. Release only our own hide so
# cancelling this lens doesn't unhide a cursor owned by another feature.
_cg=ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
for _fn in (_cg.CGDisplayHideCursor,_cg.CGDisplayShowCursor):
    _fn.argtypes=[ctypes.c_uint32]; _fn.restype=ctypes.c_int32
class _CGPoint(ctypes.Structure):
    _fields_=[('x',ctypes.c_double),('y',ctypes.c_double)]


_cg.CGWarpMouseCursorPosition.argtypes=[_CGPoint]
_cg.CGWarpMouseCursorPosition.restype=ctypes.c_int32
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
    x,y = anchor[0]-w/2,anchor[1]-h/2
    sx,sy = inverse(anchor,(x,y),scale)
    # Clip only what we capture. The lens itself remains centered on the pop.
    return Rect(x,y,w,h),Rect(sx,sy,w/scale,h/scale).intersect(bounds)


def reduce_motion():
    # Read once per opening, never on the draw/capture paths.
    try:
        with (Path.home()/'Library/Preferences/com.apple.universalaccess.plist').open('rb') as f:
            return bool(plistlib.load(f).get('reduceMotion',False))
    except (OSError,ValueError,plistlib.InvalidFileException):return False


def entrance(elapsed):
    # 80% -> 100% in TRANSITION seconds. Invert the x coordinate of Emil Kowalski's
    # cubic-bezier(.23,1,.32,1) before evaluating y; time is not the curve parameter.
    if elapsed>=TRANSITION:return 1.0
    if elapsed<=0:return .8
    lo,hi=0.,1.; t=elapsed/TRANSITION
    for _ in range(12):
        u=(lo+hi)/2
        if 3*(1-u)**2*u*.23+3*(1-u)*u*u*.32+u**3 < t:lo=u
        else:hi=u
    return 1-.2*(1-(lo+hi)/2)**3


def entrance_rect(dst,anchor,k):
    if k==1:return dst
    x,y=anchor
    return Rect(x+(dst.x-x)*k,y+(dst.y-y)*k,dst.width*k,dst.height*k)


def average_gaze(pts, *, first_pop=False):
    if not first_pop:
        return tuple(sum(axis)/len(pts) for axis in zip(*pts))
    # Newest first: about 60%, 24%, 10%, then rapidly diminishing weight.
    weights=[.4**i for i in range(len(pts))]
    total=sum(weights)
    return tuple(sum(v*w for v,w in zip(axis,weights))/total for axis in zip(*pts))


def gaze(bounds, *, first_pop=False):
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
        if xy is None or not all(math.isfinite(v) for v in (xy.x,xy.y)): break
        if f.tracker is not hist[-1].tracker:break
        if not first_pop and not (0<=xy.x<=1 and 0<=xy.y<=1):break
        pts.append((xy.x,xy.y))
    if not pts:return None
    x,y=average_gaze(pts,first_pop=first_pop)
    # Clamp the resulting anchor, not the individual offscreen samples.
    return (bounds.x+min(bounds.width-1,max(0,bounds.width*x)),
            bounds.y+min(bounds.height-1,max(0,bounds.height*y)))


def smooth_aim(previous, aim, dt):
    if aim is None or previous is None or dt >= .14:
        return aim  # Don't animate through a dropout or a stalled render.
    dx,dy=aim[0]-previous[0],aim[1]-previous[1]
    # Calm small fixation movements; catch up faster on deliberate sweeps.
    tau=.045-.023*min(1.0,math.hypot(dx,dy)/70)
    weight=-math.expm1(-max(0.0,dt)/tau)
    return (previous[0]+weight*dx,previous[1]+weight*dy)


def window_key(w):
    return (w.app.pid,w.id) if w and w.app else None


def focus():
    return window_key(ui.active_window())


def window_at(p):
    try:return ui.window_at(*p)
    except ui.UIErr:return None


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
                self.latest.append((start,img))  # When capture began, not when it finished.
                self.stop_event.wait(max(0,start+period-time.perf_counter()))
        except Exception as exc:
            self.error=repr(exc)

    def close(self):
        self.stop_event.set(); self.job.cancel(); self.latest.clear()


class Lens:
    def __init__(self,s,anchor,initial_focus,pending_focus):
        self.bounds=s.rect.copy(); self.anchor=anchor; self.display=s.name
        self.focus=initial_focus; self.pending_focus=pending_focus
        self.scale=max(1,settings.get('tracking.zoom_scale'))
        self.dst,self.src=layout(self.bounds,anchor,settings.get('tracking.zoom_width'),settings.get('tracking.zoom_height'),self.scale)
        # Capture an integer enclosing rect at native resolution, then crop in
        # image pixels (not display points) to preserve the exact fixed point.
        r=self.src
        self.image_dst=entrance_rect(r,anchor,self.scale)  # Don't stretch a clipped capture.
        x,y=math.floor(r.x),math.floor(r.y)
        box=Rect(x,y,math.ceil(r.x+r.width)-x,math.ceil(r.y+r.height)-y)
        self.box=box; self.live=bool(settings.get('tracking.zoom_live'))
        self.stream=None; self.frame_count=1
        self.img=screen.capture_rect(box,retina=True)
        self.image_at=time.perf_counter()
        rx,ry=self.img.width/box.width,self.img.height/box.height
        self.crop=Rect((r.x-x)*rx,(r.y-y)*ry,r.width*rx,r.height*ry)
        self.fade_only=reduce_motion(); self.first_draw=None; self.drawn_dst=self.image_dst
        self.point=anchor; self.opened=time.perf_counter()
        self.updated=self.opened; self.rendered=(None,0.0); self.last_hover=None
        self.focus_changed_at=0.0
        self.cursor_release=None
        self.overlay=canvas.Canvas.from_screen(s)
        try:
            self.overlay.blocks_mouse=False
            self.overlay.allows_capture=False
            self.overlay.register('draw',self.draw)
            # Own one hide for the whole lens, not one per valid gaze sample.
            if _cg.CGDisplayHideCursor(0)!=0:raise RuntimeError('Could not hide the zoom cursor')
            self.cursor_release=weakref.finalize(self,_cg.CGDisplayShowCursor,0)
            if self.live:self.stream=LiveFrames(self.box,s.refresh_rate)
        except Exception:
            self.release_cursor(); self.overlay.close(); raise

    def update_image(self):
        if self.stream is None:
            if self.image_at >= self.focus_changed_at:return
            stamp=time.perf_counter(); img=screen.capture_rect(self.box,retina=True)
        else:
            if self.stream.error:raise RuntimeError(self.stream.error)
            try: stamp,img=self.stream.latest.pop()
            except IndexError:return
            if stamp < self.focus_changed_at:return
        if (img.width,img.height)!=(self.img.width,self.img.height):
            raise RuntimeError('display scale changed')
        self.img=img; self.image_at=stamp; self.frame_count+=1

    def draw(self,c):
        if view is not self:return
        now=time.perf_counter()
        if self.first_draw is None:self.first_draw=now
        k=entrance(now-self.first_draw)
        size=1 if self.fade_only else k
        dst=entrance_rect(self.image_dst,self.anchor,size)
        alpha='ff' if k==1 else f'{round(255*k):02x}'
        c.paint.style=c.paint.Style.FILL; c.paint.color='ffffff'+alpha
        c.draw_image_rect(self.img,self.crop,dst,paint=c.paint)
        c.paint.style=c.paint.Style.STROKE; c.paint.stroke_width=2; c.paint.color='5bd9ff'+alpha
        c.draw_rect(entrance_rect(self.dst,self.anchor,size).copy().inset(1))
        p=self.point
        aiming=inside(dst,p) and now-self.updated <= .14 and not ctrl.mouse_buttons_down()
        fresh=(self.pending_focus is None and self.image_at >= self.focus_changed_at
               and (not self.live or now-self.image_at < .5))
        target=self.hover(self.target(p,dst) if aiming and fresh else None)
        self.drawn_dst=dst; self.rendered=(target,now)
        if target is not None:
            # Keep the smoothed gaze position in lens space. Only the OS hover
            # target needs rounding; mapping it back would quantize the ring.
            c.paint.stroke_width=4; c.paint.color='171717'+alpha; c.draw_circle(*p,8)
            c.paint.stroke_width=2; c.paint.color='ffffff'+alpha; c.draw_circle(*p,8)

    def displayed_target(self,aim):
        # Hover and click share the exact transform and freshness rules. The
        # overlay is click-through; move to the original pixel, not the ring.
        target,stamp=self.rendered; now=time.perf_counter()
        if self.pending_focus is not None or self.image_at < self.focus_changed_at:return None
        if not inside(self.drawn_dst,aim) or not 0 <= now-stamp <= .14:return None
        if self.live and now-self.image_at >= .5:return None
        return target

    def release_cursor(self):
        if self.cursor_release is not None:
            self.cursor_release(); self.cursor_release=None

    def hover(self,p):
        if p is None:
            self.last_hover=None;return
        if p!=self.last_hover or tuple(ctrl.mouse_pos())!=p:
            w=window_at(p)
            app=w.app if w else None
            # Warp silently and send hover to the app, including on window entry.
            # Focus is chosen once at opening, not by broadcasting mouse moves.
            if app and _cg.CGWarpMouseCursorPosition(_CGPoint(*p))==0:
                ctrl.mouse_move(*p,app=app)
            else:ctrl.mouse_move(*p)
            self.last_hover=p
        if _cg.CGCursorIsVisible():
            # WindowServer may have invalidated our hide. Reset it only if
            # the arrow is actually visible.
            self.release_cursor()
            if _cg.CGDisplayHideCursor(0)==0:
                self.cursor_release=weakref.finalize(self,_cg.CGDisplayShowCursor,0)
        return p

    def target(self,p,dst=None):
        if dst is None:dst=self.image_dst
        if not inside(self.bounds,p) or not inside(dst,p):return None
        r=self.src
        x=r.x+(p[0]-dst.x)*r.width/dst.width; y=r.y+(p[1]-dst.y)*r.height/dst.height
        return (max(math.ceil(r.x),min(round(x),math.ceil(r.x+r.width)-1)),
                max(math.ceil(r.y),min(round(y),math.ceil(r.y+r.height)-1)))


def close_lens():
    global view,refresh_job
    v,view=view,None
    if refresh_job is not None:
        cron.cancel(refresh_job);refresh_job=None
    if v is not None:
        v.release_cursor()
        if v.stream is not None:v.stream.close()
        opened.tags=[]
        v.overlay.close()


def allowed():
    # If the Talon menu directly re-enabled the stock handler, yield to it.
    return selected and enabled and not native().zoom_mouse.enabled and not actions.tracking.control_enabled()


def same_context(v):
    ss=ui.screens()
    now=time.perf_counter()
    if len(ss)!=1 or ss[0].name!=v.display or ss[0].rect!=v.bounds or now-v.opened>=12:
        return False
    current=focus()
    if v.pending_focus is None:return current is not None and current==v.focus
    if current==v.pending_focus:
        # Talon reports the activation asynchronously. Require a frame
        # captured after it, even when using the non-live lens.
        v.focus=current; v.pending_focus=None
        v.focus_changed_at=now; v.rendered=(None,0.0)
        return True
    return now-v.opened < FOCUS_TIMEOUT and (current is None or current==v.focus)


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


def show(s,p):
    global view,refresh_job
    initial_focus=focus()
    # Exclude the menu bar and Dock, where an off-workspace AeroSpace window
    # can still have a sliver of its frame on screen.
    w=window_at(p) if inside(s.visible_rect,p) else None
    target=window_key(w)
    pending_focus=None
    if target is not None and target!=initial_focus:
        try:
            if not w.focus():return
        except ui.UIErr:
            return  # Never fall back to a click to activate the window.
        pending_focus=target
    view=Lens(s,p,initial_focus,pending_focus)
    opened.tags=['user.samwho_anchor_open']
    try:
        view.overlay.freeze()
        refresh_job=cron.interval('16ms',refresh)
    except Exception:
        close_lens(); raise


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
    onboard=sys.modules.get('user.samwho.anchored_zoom.native_calibration')
    if not allowed() or getattr(onboard,'run',None) is not None:return
    if view is not None:
        if view.pending_focus is None and time.perf_counter()-view.opened>.12:finish(True)
        return
    if time.perf_counter()-last_click<.10:return
    ss=ui.screens()
    if len(ss)!=1:return
    p=gaze(ss[0].rect,first_pop=True)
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


def select_engine(use):
    global selected,enabled
    close_lens()
    if use:
        native().config.eye_avg=10
        if not selected or native().zoom_mouse.enabled:
            was_on=actions.tracking.control_zoom_enabled()
            # Turn off the stock handler before taking ownership of the toggle.
            selected=False
            actions.tracking.control_zoom_toggle(False)
            enabled=was_on;selected=True
    elif selected:
        was_on=enabled or native().zoom_mouse.enabled
        selected=enabled=False
        actions.tracking.control_zoom_toggle(was_on)


def on_ready():
    if app.platform=='mac':
        select_engine(storage.get(ENGINE_KEY,'anchored')!='standard')


@mod.action_class
class Actions:
    def samwho_anchored_zoom(use: bool):
        """Select the pop zoom engine and remember the choice across restarts."""
        select_engine(use)
        storage.set(ENGINE_KEY,'anchored' if use else 'standard')

    def samwho_anchored_cancel():
        """Dismiss the lens without moving or clicking."""
        close_lens()


# Reload can remove the refresh timer without a normal lens close.
def release_lens_cursor():
    if view is not None:view.release_cursor()


rctx.register(free_eval='release()', release=release_lens_cursor)
noise.register('pop',pop)
ui.register('screen_change',lambda *_:close_lens())
app.register('ready',on_ready)
