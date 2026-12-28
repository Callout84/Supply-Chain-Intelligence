"""Demonstração do HTML real em Chromium (1920×1080, 12 fps). Requer FFmpeg."""
import argparse,hashlib,json,os,subprocess,tempfile
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
WIDTH,HEIGHT,FPS=1920,1080,12
def make_demo(binary=None):
    with tempfile.TemporaryDirectory(prefix='sci-demo-') as work:
        folder=Path(work); count=0
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=binary,args=['--no-sandbox','--disable-dev-shm-usage'])
            ctx=browser.new_context(viewport={'width':WIDTH,'height':HEIGHT},device_scale_factor=1,reduced_motion='reduce',accept_downloads=True)
            ctx.route('**/*',lambda route: route.abort() if route.request.url.startswith(('http:','https:')) else route.continue_())
            page=ctx.new_page(); errors=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto((ROOT/'index.html').as_uri(),wait_until='load'); page.wait_for_selector('.js-plotly-plot',timeout=60000)
            def settle(): page.wait_for_timeout(650)
            def capture(hold=1):
                nonlocal count
                name=folder/f'{count:04}.png';page.screenshot(path=str(name),animations='disabled'); count+=1
                for _ in range(hold-1): os.link(name,folder/f'{count:04}.png');count+=1
            settle()
            page.screenshot(path=str(ROOT/'assets/qa-desktop.png'),animations='disabled')
            page.evaluate("""()=>{const c=document.createElement('div');c.id='demo-pointer';c.style='position:fixed;width:18px;height:18px;border:2px solid #fff;box-shadow:0 0 0 4px #22D3EE66;background:#22D3EE44;border-radius:50%;z-index:99999;pointer-events:none;left:30px;top:40px;transform:translate(-50%,-50%);display:none';document.body.appendChild(c)}""")
            xy=[30,40]
            def move(selector,frames=4):
                target=page.locator(selector).first
                target.scroll_into_view_if_needed()
                b=target.bounding_box(); assert b and b['width'] and b['height'],selector
                tx,ty=b['x']+b['width']/2,b['y']+b['height']/2
                for i in range(1,frames+1):
                    x=xy[0]+(tx-xy[0])*i/frames;y=xy[1]+(ty-xy[1])*i/frames
                    page.mouse.move(x,y)
                    page.evaluate("([x,y])=>{let c=document.getElementById('demo-pointer');c.style.display='block';c.style.left=x+'px';c.style.top=y+'px'}",[x,y])
                    capture()
                xy[:]=[tx,ty]; return target
            def click(selector,hold=14):
                move(selector).click();settle();capture(hold)
            def choose(selector,hold=18):
                target=move(selector);values=target.locator('option').evaluate_all("a=>a.filter(x=>!x.disabled).map(x=>x.value)")
                cur=target.input_value(); new=next(v for v in values if v!=cur and v not in ('','all','*'))
                target.select_option(new);settle();capture(hold)
            # User-visible v2 controls: actual map layer and route-stage switches,
            # a synced global filter, quick scenario and transfer to full simulator.
            capture(18)
            choose('#map-scope',14)
            choose('#map-mode',14)
            choose('#map-mode',10)  # return to routes
            choose('#region',12)
            slider=move('#quick-freight')
            before=page.locator('#quick-results').inner_text()
            slider.focus(); page.keyboard.press('End'); settle()
            assert page.locator('#quick-results').inner_text()!=before
            capture(12)
            click('#quick-open',14)
            assert page.locator('#view-optimization').is_visible()
            click('[data-view="demand"]',12)
            if page.locator('#download-csv').is_visible():
                move('#download-csv')
                with page.expect_download(timeout=15000) as evt: page.locator('#download-csv').click()
                assert evt.value.path().stat().st_size>100
            capture(max(12,156-count))
            assert not errors, errors
            browser.close()
        assert 120<=count<=180,count
        out=ROOT/'assets/demo.gif'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-framerate',str(FPS),'-i',str(folder/'%04d.png'),'-filter_complex','[0:v]split[a][b];[a]palettegen=stats_mode=diff:max_colors=192[p];[b][p]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle','-loop','0',str(out)],check=True)
        with Image.open(out) as gif:
            duration=0
            for i in range(gif.n_frames):gif.seek(i);duration+=gif.info.get('duration',0)
            meta={'width':gif.width,'height':gif.height,'frames':gif.n_frames,'duration_ms':duration,'fps':FPS,'bytes':out.stat().st_size,'html_sha256':hashlib.sha256((ROOT/'index.html').read_bytes()).hexdigest()}
            assert (gif.width,gif.height)==(WIDTH,HEIGHT) and 10000<=duration<=15000
        (ROOT/'docs/demo_metadata.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta,indent=2))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--chromium',default=os.environ.get('SCI_CHROMIUM'));make_demo(a.parse_args().chromium)
