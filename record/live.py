"""Film the running services. Each step becomes a short clip, joined with subtitles later."""
import json, os, re, subprocess, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path[:0] = ["metabase", "."]
from client import STATE_FILE, Metabase, load_env_file
load_env_file()
OUT = Path("record/clips"); OUT.mkdir(parents=True, exist_ok=True)
D = "http://localhost:8000"; PW = os.environ["DJANGO_SUPERUSER_PASSWORD"]
CUR = """()=>{const add=()=>{if(document.getElementById('__cur')||!document.body)return;const d=document.createElement('div');d.id='__cur';d.style.cssText='position:fixed;left:0;top:0;width:26px;height:34px;z-index:2147483647;pointer-events:none;display:none';d.innerHTML='<svg viewBox="0 0 26 34" width="26" height="34"><path d="M2 2v25l6-6 5 11 5-2-5-11h9z" fill="#10131f" stroke="#fff" stroke-width="2"/></svg>';document.body.append(d)};add()}"""
class Cam:
    def __init__(s, page): s.p, s.x, s.y = page, 640, 300
    def open(s, name): s.name = name; s.ff = subprocess.Popen(["ffmpeg","-y","-v","error","-f","image2pipe","-c:v","mjpeg","-framerate","30","-i","-","-c:v","libx264","-crf","16","-preset","veryfast","-pix_fmt","yuv420p","-r","30",str(OUT/f"{name}.mp4")], stdin=subprocess.PIPE)
    def close(s): s.put(8); s.p.screenshot(path=OUT/f"{s.name}.jpg", type="jpeg", quality=80); s.ff.stdin.close(); assert s.ff.wait() == 0; print("clip", s.name, flush=True)
    def put(s, n=1):
        b = s.p.screenshot(type="jpeg", quality=93)
        for _ in range(n): s.ff.stdin.write(b)
    def show(s):
        s.p.evaluate(CUR); s.p.evaluate("([x,y])=>{const c=document.getElementById('__cur');c.style.display='block';c.style.transform=`translate(${x}px,${y}px)`}", [s.x, s.y])
    def goto(s, url, wait=None, hold=20):
        s.p.goto(url); 
        if wait: s.p.wait_for_selector(wait, timeout=60000)
        s.p.wait_for_timeout(700); s.show(); s.put(hold)
    def ease(s, n): return [(lambda u: u*u*(3-2*u))(i/n) for i in range(1, n+1)]
    def move(s, loc):
        loc.scroll_into_view_if_needed(); s.p.wait_for_timeout(150); b = loc.bounding_box(); x0, y0 = s.x, s.y; x, y = b["x"] + min(b["width"]*.5, 160), b["y"] + b["height"]*.5
        for u in s.ease(14): s.x, s.y = x0+(x-x0)*u, y0+(y-y0)*u; s.show(); s.put()
    def click(s, loc, after=500): s.move(loc); s.put(4); loc.click(); s.p.wait_for_timeout(after); s.show(); s.put(10)
    def type(s, loc, text):
        s.move(loc); loc.click(); loc.fill("")
        for i in range(1, len(text)+1): loc.fill(text[:i]); s.put(2)
    def wheel(s, total, n=40):
        s.p.mouse.move(640, 400)
        for _ in range(n): s.p.mouse.wheel(0, total/n); s.p.wait_for_timeout(15); s.put()
def login(ctx, user, path="/admin/"):
    p = ctx.new_page(); p.goto(f"{D}/admin/login/?next={path}"); p.fill("#id_username", user); p.fill("#id_password", PW); p.click("input[type=submit]"); p.wait_for_load_state(); return p
with sync_playwright() as pw:
    b = pw.chromium.launch(); new = lambda: b.new_context(viewport={"width":1280,"height":620}, device_scale_factor=1.5, color_scheme="light", reduced_motion="reduce")
    admin = Cam(login(new(), "admin")); A = admin.p
    admin.open("docs"); admin.goto(D+"/api/docs/", ".opblock", 45); admin.wheel(1500, 70); admin.close()
    bill = json.loads(subprocess.check_output(["docker","compose","exec","-T","db","psql","-U","hrcm","-d","hrcm","-tAc","INSERT INTO medical_records_billing (patient_id, bill_date, total_amount, amount_paid, is_flagged) VALUES (16, '2026-12-12', 138000, 0, false) RETURNING id"]).split()[0])
    admin.open("claim"); admin.goto(D+"/admin/medical_records/insuranceclaim/add/", "#id_patient", 25)
    admin.type(A.locator("#id_patient"), "16"); admin.type(A.locator("#id_bill"), str(bill)); admin.type(A.locator("#id_provider"), "Insurer D"); admin.type(A.locator("#id_policy_number"), "POL-DEMO-1"); admin.type(A.locator("#id_claim_amount"), "120000"); admin.type(A.locator("#id_claim_date"), "2026-12-15")
    admin.click(A.locator("input[name=_save]"), 1200); admin.put(20); admin.close()
    admin.open("outbox"); admin.goto(D+"/admin/kafka_streaming/outboxevent/", "#result_list", 1)
    for _ in range(20):
        if "None" not in A.locator("#result_list tbody tr").first.inner_text() and " - " not in A.locator("#result_list tbody tr").first.inner_text() and A.locator("#result_list tbody tr").first.locator(".field-published_at").inner_text().strip() not in ("-", ""): break
        A.wait_for_timeout(1000); A.reload(); 
    admin.show(); admin.put(15); admin.move(A.locator("#result_list tbody tr").first.locator(".field-published_at")); admin.close()
    claim = json.loads(subprocess.check_output(["docker","compose","exec","-T","db","psql","-U","hrcm","-d","hrcm","-tAc","SELECT MAX(id) FROM medical_records_insuranceclaim"]))
    for _ in range(40):
        n = subprocess.check_output(["docker","compose","exec","-T","db","psql","-U","hrcm","-d","hrcm","-tAc",f"SELECT COUNT(*) FROM medical_records_claimprediction WHERE source='spark' AND claim_id={claim}"]).strip()
        if n == b"1": break
        A.wait_for_timeout(2000)
    print("claim", claim, "spark predictions", n)
    admin.open("score"); admin.goto(D+"/admin/medical_records/claimprediction/?source=spark", "#result_list", 15); admin.move(A.locator("#result_list tbody tr").first.locator(".field-approval_probability")); admin.close()
    m = Metabase(); m.wait_until_ready(); m.sign_in(); state = json.loads(STATE_FILE.read_text()); c = new(); c.add_cookies([{"name":"metabase.SESSION","value":m.session,"url":m.url}]); mb = Cam(c.new_page())
    mb.p.goto(f"{m.url}/dashboard/{state['dashboard']}"); mb.p.wait_for_function("()=>document.title.includes('Healthcare Revenue Cycle')", timeout=60000); mb.p.wait_for_timeout(9000)
    mb.open("metabase"); mb.show(); mb.put(50); mb.wheel(950, 90); mb.put(20); mb.close()
    lv = Cam(new().new_page()); L = lv.p; live = lambda i: L.wait_for_function("i=>document.getElementById(i).textContent.startsWith('Live from PostgreSQL')", arg=i, timeout=30000)
    L.goto(D+"/demo/"); live("source"); lv.open("app"); lv.show(); lv.put(40); lv.click(L.locator("[data-stage=payments]"), 300); lv.wheel(330, 24); lv.put(50); lv.close()
    L.evaluate("scrollTo(0,0)"); lv.open("bill"); lv.move(L.locator('#worst [data-bill="830"]')); lv.put(6); L.locator('#worst [data-bill="830"]').click(); live("billsource"); L.wait_for_timeout(300); lv.show(); lv.put(50); lv.wheel(330, 24); lv.put(60); lv.close()
    L.evaluate("scrollTo(0,0)"); lv.open("tenfold"); lv.click(L.locator('[data-example="322"]'), 800); lv.put(70); lv.close()
    an = Cam(login(new(), "analyst")); an.open("analyst"); an.goto(D+"/api/analytics/denial_rate/", ".response-info", 60); an.close()
    an.open("refused"); an.goto(D+"/api/patients/", ".response-info", 60); an.close()
    dr = Cam(login(new(), "doctor")); R = dr.p; dr.open("doctor"); dr.goto(D+"/api/patients/", ".response-info", 40); dr.wheel(260, 25); dr.close()
    dr.open("hidden"); dr.goto(D+"/api/patients/50/", ".response-info", 50); dr.close()
    dr.open("emergency"); dr.goto(D+"/api/docs/", ".opblock", 5); op = R.locator(".opblock", has_text="emergency-access").first; op.scroll_into_view_if_needed(); R.wait_for_timeout(300); dr.put(10)
    dr.click(op.locator(".opblock-summary").first, 900); dr.click(op.locator(".try-out__btn"), 700); dr.type(op.locator("input[placeholder=patient_id]"), "50"); dr.type(op.locator("textarea").first, '{"reason": "Collapsed in the waiting room"}'); dr.click(op.locator(".execute"), 1800)
    live = op.locator(".live-responses-table").first; live.scroll_into_view_if_needed(); R.wait_for_timeout(300); dr.move(live.locator(".response-col_status").last); dr.put(10); dr.close()
    dr.open("opened"); dr.goto(D+"/api/patients/50/", ".response-info", 50); dr.close()
    admin.open("audit"); admin.goto(D+"/admin/access/auditevent/?q=patients", "#result_list", 40); admin.close()
    b.close()
