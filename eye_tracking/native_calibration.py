"""Run Talon's native Tobii 5 fitter on a denser, edge-inclusive grid."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import json
import struct
import sys
import time
import zlib

from talon import Context, Module, actions, app, cron, ui
from talon.scripting import rctx

mod = Module()
mod.tag('samwho_native_extra_calibrating', desc='Extra on-device calibration is running')
active = Context()
run = None
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='tobii-calibration-read')
ROOT = Path.home() / 'Library/Application Support/TalonExtraCalibration/on-device'
# The tracker saved only the last 14 submissions of a 25-point batch.
GRID = (
    [(x,.01) for x in (.015,.25,.50,.75,.985)]
    + [(.50,.23), (.08,.50), (.50,.50), (.92,.50), (.50,.77)]
    + [(x,.99) for x in (.015,.33,.67,.985)]
)


def builtins():
    return sys.modules['talon.plugins.eye_mouse'], sys.modules['talon.track.tobii']


def zoom_open():
    plugin = sys.modules.get('talon.plugins.eye_zoom_mouse')
    return plugin is not None and plugin.zoom_mouse.state == plugin.STATE_OVERLAY


def pattern(point):
    # A single fit batch prevents intermediate commits on a normal cancel.
    return [[point(.5,.5), *(point(x,y) for x,y in GRID if (x,y)!=(.5,.5))]]


def target_table(data, *, provisional=False):
    """Decode only the known ET5 envelope and point table, not the eye model."""
    if len(data)<112: raise ValueError('Short calibration profile')
    end,=struct.unpack_from('<I',data)
    if not 100<=end<=len(data)-8 or struct.unpack_from('<I',data,24)[0]+88!=end:
        raise ValueError('Unknown calibration format')
    outer,=struct.unpack_from('<I',data,20)
    inner,=struct.unpack_from('<I',data,92)
    if zlib.crc32(data[96:end+4])!=inner or not (outer==inner or (provisional and outer==0)):
        raise ValueError('Profile checksum mismatch')
    count,=struct.unpack_from('<I',data,end+4)
    if end+8+40*count!=len(data): raise ValueError('Invalid point table')
    return [struct.unpack_from('<ff',data,end+8+40*i) for i in range(count)]


def download(tracker, tobii):
    reply=tracker.cmd(tobii.CALIBRATE_DOWNLOAD,timeout=5.)
    if len(reply)!=1 or not isinstance(reply[0],(bytes,bytearray)) or not reply[0]:
        raise RuntimeError('Tracker did not return a calibration profile.')
    return bytes(reply[0])


def identity(screen, tracker):
    r=screen.rect
    return [screen.name,[r.x,r.y,r.width,r.height],str(tracker.serial)]


def save_backup(tracker,tobii,path,key):
    before=download(tracker,tobii)
    if before!=path.read_bytes():
        raise RuntimeError('Talon’s saved profile and tracker disagree. Restart Talon to reload the saved profile before trying again.')
    target_table(before)
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    folder=ROOT/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder.mkdir(mode=0o700)
    (folder/'before.bin').write_bytes(before)
    (folder/'setup.json').write_text(json.dumps(key))
    return folder,before


def verify(tracker,tobii,path,before,folder,applied):
    current=download(tracker,tobii)
    (folder/'after.bin').write_bytes(current)
    saved=path.read_bytes()==current
    targets=target_table(current,provisional=not applied and not saved)
    retained=[(x,y) for x,y in GRID if any(abs(x-u)<.001 and abs(y-v)<.001 for u,v in targets)]
    result=dict(applied=applied,changed=current!=before,saved=saved,
                recorded=len(targets),retained=len(retained),requested=len(GRID),targets=targets)
    (folder/'result.json').write_text(json.dumps(result,indent=2))
    return result


def release(t):
    if t.job is not None:cron.cancel(t.job)
    if t.pattern is not None and t.mouse.calib.tests is t.pattern:
        t.mouse.calib.tests=t.original
    active.tags=[]


def end():
    global run
    t,run=run,None
    if t is not None:release(t)


class Run:
    def __init__(self,mouse,tobii,tracker,screen):
        self.mouse,self.tobii,self.tracker=mouse,tobii,tracker
        self.key=identity(screen,tracker)
        self.path=Path(mouse.config.calib_file)
        self.original=self.pattern=self.job=None
        self.folder=self.before=None
        self.phase='backup'
        self.cancelled=False
        self.f=pool.submit(save_backup,tracker,tobii,self.path,self.key)

    def same_setup(self):
        displays=ui.screens()
        return (len(displays)==1 and self.mouse.tracker is self.tracker
                and identity(displays[0],self.tracker)==self.key)

    def begin(self):
        self.folder,self.before=self.f.result()
        if self.cancelled:end();return
        if not self.same_setup() or self.mouse.calib.running:
            raise RuntimeError('Display, tracker, or calibration state changed.')
        cal=self.mouse.calib
        self.original=cal.tests
        self.pattern=pattern(self.mouse.Point2d)
        cal.tests=self.pattern
        self.phase='calibrating'
        self.started=time.perf_counter()
        # Talon owns point timing, the device protocol, and saving calib.bin.
        actions.tracking.calibrate()

    def tick(self):
        try:
            if self.phase=='backup':
                if self.f.done():self.begin()
                return
            if self.phase=='calibrating':
                cal=self.mouse.calib
                if cal.running:
                    if not self.same_setup() or cal.tests is not self.pattern:
                        self.cancel()
                    return
                if time.perf_counter()-self.started<1.5:return
                self.phase='verify'
                self.f=pool.submit(verify,self.tracker,self.tobii,self.path,self.before,self.folder,cal.success)
                return
            if not self.f.done():return
            result=self.f.result()
            end()
            if not result['applied'] and not result['saved']:
                body=f'Calibration stopped before fitting. Talon kept the previous profile. Restart Talon before retrying.'
            elif not result['applied']:
                body='Calibration stopped before fitting; the saved profile is still on the tracker.'
            elif result['changed'] and result['saved'] and result['retained']==len(GRID):
                body=f'Tobii applied and saved a model with all {len(GRID)} targets. The previous profile is backed up.'
            elif not result['changed']:
                body='The tracker profile did not change.'
            else:
                body=f'Tracker changed; {result["retained"]}/{len(GRID)} requested dots confirmed. Saved file matches: {result["saved"]}.'
            print(f'Extra Tobii calibration: {body} Report: {self.folder}')
            app.notify(title='Extra calibration check complete',body=body)
        except Exception as exc:
            try:
                if self.phase=='calibrating' and self.mouse.calib.running:self.mouse.calib_stop()
            finally:
                end()
            print(f'Extra Tobii calibration: {exc!r}; backup: {self.folder}')
            app.notify(title='Extra calibration stopped',body=str(exc))

    def cancel(self):
        self.cancelled=True
        if self.phase=='calibrating' and self.mouse.calib.running:
            self.mouse.calib_stop()  # Still read back to detect a fit that had already committed.


@mod.action_class
class Actions:
    def samwho_native_extra_calibration_start():
        """Run a 14-target on-device Tobii 5 calibration and back up the current profile."""
        global run
        if run is not None:return
        mouse,tobii=builtins(); tracker=mouse.tracker
        displays=ui.screens()
        if (tracker is None or tracker.name!='Tobii 5' or len(displays)!=1 or mouse.calib.running
                or actions.tracking.control_enabled() or zoom_open()):
            app.notify(title='Extra calibration unavailable',body='Use one display and a connected Tobii 5. Close the zoom lens or turn off continuous gaze control first.');return
        run=Run(mouse,tobii,tracker,displays[0])
        try:
            active.tags=['user.samwho_native_extra_calibrating']
            run.job=cron.interval('100ms',run.tick)
        except Exception:
            end();raise

    def samwho_native_extra_calibration_cancel():
        """Cancel the extra Tobii calibration and check whether a fit committed."""
        if run is not None:run.cancel()


def unload():
    if run is not None:
        run.cancel();end()


rctx.register(free_eval='cleanup()',cleanup=unload)
