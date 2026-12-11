import os, re, uuid, sqlite3, secrets, time, json, base64, threading, urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from flask import Flask, request, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
def _pick_db_path():
    # Use DB_PATH if set. Otherwise use the app folder, falling back to /tmp when the folder is read-only (e.g. on Heroku).
    env = os.environ.get('DB_PATH')
    if env:
        return env
    local = os.path.join(BASE, 'dashboard.db')
    try:
        with open(local, 'a'):
            pass
        return local
    except OSError:
        return os.path.join('/tmp', 'dashboard.db')

DB_PATH = _pick_db_path()
SESSION_SECONDS = 2 * 60 * 60
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024

UNITS = ['Hour', 'Day', 'Month', 'Year', 'Lifetime']
USD_LKR_RATE = 350                      # fixed display rate: $1 = Rs 350
SL_TZ = timezone(timedelta(hours=5, minutes=30))   # Sri Lanka time (no DST)
LAST_SEEN = {}                          # name -> unix time of last activity (for "online now")
AWAY_SECONDS = 15 * 60                  # coming back after this long counts as "online again"
ONLINE_SECONDS = 3 * 60                 # seen within this long = online now
DEFAULT_ADMIN_USER = '-@ShadowXcheatZz'
DEFAULT_ADMIN_PASS_HASH = 'scrypt:32768:8:1$ytqB0bcD1xPR0h7B$e3a7b965a93336ad98c1cd807ee87e7d4849b26a3b9ed9c71edabf4c36bd746b820030bed5216cb371ffd6e05ef39d18f105016ccd2f05c8c104683d31b7ac14'

INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>ShadowXcheatZz | Reseller Portal</title>\n<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n<link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@400;500;600;700&display=swap" rel="stylesheet">\n<style>\n:root{--bg:#0a0614;--panel:#120b22;--line:#2a1c4a;--txt:#ece8ff;--mut:#8f84b4;--acc:#8b5cf6;--acc2:#6d28d9;--red:#ff3b5c;--ok:#22c55e;--ease:cubic-bezier(.2,.8,.2,1)}\n*{box-sizing:border-box}\nhtml,body{margin:0;background:radial-gradient(ellipse at 50% -10%,#24124a 0%,var(--bg) 55%) fixed;color:var(--txt);font-family:Roboto,"Segoe UI",system-ui,-apple-system,sans-serif;font-size:14px;line-height:1.45;min-height:100%}\n.hidden{display:none!important}\nh1{font-size:18px;margin:0;font-weight:700}\nh2{font-size:15px;margin:0 0 12px;font-weight:600}\n.eyebrow{font-size:10px;letter-spacing:2px;color:var(--mut);text-transform:uppercase}\n.muted{color:var(--mut);font-size:12px}\n.mono{font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all}\n.empty{text-align:center;color:var(--mut);padding:14px}\n\n/* login */\n.login-screen{position:fixed;inset:0;display:grid;place-items:center;padding:18px;z-index:20;transition:opacity .35s var(--ease)}\n.login-screen.leaving{opacity:0;transform:scale(.98)}\n.login-card{width:100%;max-width:340px;background:linear-gradient(180deg,#170e2e,#0e0820);border:1px solid var(--line);border-radius:18px;padding:26px 22px;box-shadow:0 0 40px rgba(139,92,246,.18);animation:cardFade .4s ease}\n.login-card .field{margin-top:12px}\n.login-hint{text-align:center;margin-top:16px;font-size:12px;color:#fff;font-weight:600}\n.login-loading{display:none;align-items:center;justify-content:center;gap:9px;margin:14px auto 0;color:#c9a8ff;font-size:12px;letter-spacing:1px}.login-loading.show{display:flex}.login-spinner{width:16px;height:16px;border:2px solid rgba(190,145,255,.25);border-top-color:#c47bff;border-right-color:#ffad55;border-radius:50%;animation:loginSpin .7s linear infinite;flex:0 0 auto}\n.hg-row{display:flex;align-items:center;gap:12px;margin:16px 0;padding:14px;border:1px solid rgba(139,92,246,.35);border-radius:12px;cursor:pointer;color:#efe9ff;font-weight:600}\n.hg-row input{width:22px;height:22px;margin:0;accent-color:#8b5cf6;flex:0 0 auto}\n.hg-loading{display:flex;align-items:center;justify-content:center;gap:10px;color:#c9a8ff;padding:24px 0;font-size:14px;letter-spacing:1px}\n.welcome-splash{position:fixed;inset:0;z-index:60;display:grid;place-items:center;background:radial-gradient(circle at 50% 40%,#1b1033,#07050d 70%);transition:opacity .45s ease}\n.welcome-splash.out{opacity:0}\n.ws-inner{text-align:center;animation:wsIn .5s ease both}\n.ws-logo{font-weight:800;letter-spacing:3px;color:#c9a8ff;font-size:14px}\n.ws-name{margin:12px 0 18px;font-size:22px;font-weight:700;color:#fff}\n.ws-bar{width:180px;height:4px;border-radius:4px;background:rgba(255,255,255,.12);overflow:hidden;margin:0 auto}\n.ws-bar span{display:block;height:100%;width:0;background:linear-gradient(90deg,#8b5cf6,#ffad55);animation:wsBar 1.2s ease forwards}\n@keyframes wsIn{from{opacity:0;transform:translateY(10px) scale(.97)}to{opacity:1;transform:none}}\n@keyframes wsBar{to{width:100%}}\n@keyframes cardFade{from{opacity:0}to{opacity:1}}\n.login-card .btn:hover,.login-card .btn:active,.login-card button:hover,.login-card button:active{transform:none!important}\n.vps-tabs{display:flex;gap:8px;margin:12px 0;flex-wrap:wrap}\n.vps-tab{flex:1;min-width:110px;padding:10px;border-radius:12px;border:1px solid var(--line);background:transparent;color:#efe9ff;font-weight:700;cursor:pointer}\n.vps-tab.active{background:linear-gradient(90deg,#7c3aed,#a855f7);border-color:transparent}\n.vps-grid{display:grid;grid-template-columns:1fr;gap:12px}\n@media(min-width:720px){.vps-grid{grid-template-columns:1fr 1fr}}\n.vps-card{border:1px solid var(--line);border-radius:16px;padding:16px;background:linear-gradient(180deg,#140c26,#0c0716)}\n.vps-top{display:flex;justify-content:space-between;align-items:center}\n.vps-price{font-size:28px;font-weight:800;margin:8px 0}\n.vps-price small{font-size:13px;color:#a79bc4;font-weight:500}\n.vps-specs{list-style:none;padding:0;margin:0 0 14px;color:#cfc6e6;font-size:14px;line-height:1.9}\n.vps-pill{display:inline-block;padding:6px 12px;border-radius:999px;font-size:12px;font-weight:700}\n.vps-pill.pend{background:rgba(250,204,21,.15);color:#fde047}\n.vps-pill.off{background:rgba(148,163,184,.15);color:#cbd5e1}\n.vps-pill.rej{background:rgba(239,68,68,.15);color:#fca5a5}\n.vps-active{width:100%;padding:12px;border-radius:12px;border:0;background:linear-gradient(90deg,#16a34a,#22c55e);color:#fff;font-weight:800;letter-spacing:.3px;cursor:default}\n.vps-cred{font-size:14px;margin:6px 0;color:#e9e3ff}\n.vps-total{font-size:16px;margin:12px 0}\n.vps-row{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding:10px 0;border-bottom:1px solid var(--line);font-size:14px}\n@keyframes loginSpin{to{transform:rotate(360deg)}}.login-card button:disabled{opacity:.78;cursor:wait;transform:none}\n@keyframes cardIn{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}\n\n/* app shell */\n.app{min-height:100vh}\n.app.entering{animation:appIn .55s var(--ease)}\n@keyframes appIn{from{opacity:0;transform:translateY(16px) scale(.99)}to{opacity:1;transform:none}}\n.wrap{max-width:1000px;margin:0 auto;padding:12px 14px 40px}\nheader{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:10px 0 14px;border-bottom:1px solid var(--line);margin-bottom:12px}\n.brand{font-size:16px;font-weight:700}\n.brand span{color:var(--acc)}\n.headright{display:flex;align-items:center;gap:8px;flex-wrap:wrap}\n.settings-trigger{width:42px;height:42px;display:grid;place-items:center;border:1px solid var(--line);border-radius:12px;background:linear-gradient(145deg,#1b1032,#0c0719);color:#c4a7ff;font-size:23px;cursor:pointer;box-shadow:0 5px 16px rgba(0,0,0,.25);transition:transform .18s var(--ease),border-color .2s,background .2s}\n.settings-trigger:hover{transform:translateY(-1px);border-color:var(--acc);background:linear-gradient(145deg,#29164a,#120b22)}\n.settings-trigger:active{transform:scale(.95)}\n.pill{font-size:12px;border:1px solid var(--line);background:#0c0719;border-radius:999px;padding:6px 12px;color:var(--mut)}\n.pill b{color:var(--txt)}\nfooter{text-align:center;color:#5b5080;font-size:11px;letter-spacing:1.5px;margin-top:24px}\n\n/* nav */\n#nav{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px}\n#nav button{font:inherit;font-size:12px;font-weight:600;letter-spacing:.5px;padding:8px 13px;border-radius:10px;border:1px solid var(--line);background:#0c0719;color:var(--mut);cursor:pointer}\n#nav button.active{background:linear-gradient(135deg,var(--acc),var(--acc2));border-color:transparent;color:#fff;box-shadow:0 6px 18px rgba(139,92,246,.35)}\n#nav button:hover:not(.active){color:var(--txt);border-color:#3d2a66}\n\n.settings-backdrop{display:none;position:fixed;inset:0;background:rgba(0,0,0,.62);z-index:70;backdrop-filter:blur(3px)}\n.settings-backdrop.open{display:block}\n.settings-menu{display:block;position:fixed;z-index:71;left:0;top:0;bottom:0;width:min(310px,86vw);overflow-y:auto;padding:18px 14px 28px;background:linear-gradient(180deg,#170e2e,#090611);border-right:1px solid var(--line);box-shadow:18px 0 50px rgba(0,0,0,.55);transform:translateX(-105%);transition:transform .28s var(--ease);visibility:hidden}\n.settings-menu.open{transform:translateX(0);visibility:visible}\n.settings-menu button{display:block;width:100%;font:inherit;font-size:13px;font-weight:600;padding:11px 12px;margin:6px 0;border:1px solid var(--line);border-radius:10px;color:var(--mut);background:#120b22;cursor:pointer;text-align:left}\n.settings-menu button.active{background:linear-gradient(135deg,var(--acc),var(--acc2));color:#fff;border-color:transparent}\n.drawer-title{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:5px 2px 14px;margin-bottom:10px;border-bottom:1px solid var(--line)}\n.drawer-title b{font-size:15px}.drawer-section{font-size:10px;letter-spacing:1.6px;color:var(--mut);text-transform:uppercase;margin:16px 4px 6px}\n.drawer-actions{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-top:8px}.drawer-actions .btn{width:100%}\n.proof-image{display:block;max-width:100%;max-height:65vh;margin:10px auto;border-radius:12px}\n.ticket{border:1px solid var(--line);background:#0c0719;border-radius:12px;padding:12px;margin:10px 0}\n.ticket-message{padding:8px 10px;margin:7px 0;border-left:2px solid var(--acc);background:#120b22;border-radius:7px}\n.ticket-message small{color:var(--mut)}\n.download-item{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid #1d1338}\n/* pages + panels */\n.page{display:none}\n.page.active{display:block;animation:pageIn .45s var(--ease)}\n@keyframes pageIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}\n.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}\n.panel{background:linear-gradient(180deg,#140c26,#0d0719);border:1px solid var(--line);border-radius:16px;padding:16px;margin-bottom:12px;transition:transform .3s var(--ease),box-shadow .3s var(--ease),border-color .3s}\n.panel:hover{border-color:#3d2a66;box-shadow:0 12px 28px rgba(0,0,0,.4)}\n.grid .panel{margin-bottom:0}\n.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:12px}\n.stat{background:#0d0719;border:1px solid var(--line);border-radius:14px;padding:12px}\n.stat small{display:block;color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:1px}\n.stat strong{display:block;font-size:20px;margin-top:4px;color:#fff}\n.notice{background:#0c0719;border:1px dashed #3d2a66;border-radius:12px;padding:10px 12px;font-size:12px;color:var(--mut);margin:10px 0}\n\n/* forms */\n.field{margin-bottom:10px}\n.field label{display:block;font-size:12px;color:var(--mut);margin-bottom:5px}\ninput,select,textarea{width:100%;font:inherit;font-size:14px;color:var(--txt);background:#05030b;border:1px solid var(--line);border-radius:10px;padding:10px 12px;outline:none;transition:border-color .25s,box-shadow .25s}\ninput:focus,select:focus,textarea:focus{border-color:var(--acc);box-shadow:0 0 0 3px rgba(139,92,246,.2)}\ntextarea{min-height:90px;font-family:ui-monospace,Consolas,monospace;font-size:13px}\n\n/* buttons */\n.btn{position:relative;overflow:hidden;font:inherit;font-size:13px;font-weight:600;padding:9px 14px;border-radius:10px;border:1px solid var(--line);background:#0c0719;color:var(--txt);cursor:pointer;transition:transform .18s var(--ease),box-shadow .25s var(--ease),filter .25s}\n.btn:hover{transform:translateY(-1px);filter:brightness(1.1)}\n.btn:active{transform:scale(.97)}\n.btn.primary{background:linear-gradient(135deg,var(--acc),var(--acc2));border-color:transparent;color:#fff;box-shadow:0 8px 20px rgba(139,92,246,.3)}\n.btn.primary:hover{box-shadow:0 10px 26px rgba(139,92,246,.45)}\n.btn.wide{display:block;width:100%;margin-top:8px}\n.btn.danger{border-color:#5a1a2a;color:#ff8ea0;background:#1a0a12}\n.btn.danger:hover{background:var(--red);color:#fff;border-color:transparent}\n.btn.gold{border-color:#4a3a10;color:#fbd46a}\n.ripple{position:absolute;border-radius:50%;background:rgba(255,255,255,.35);transform:scale(0);animation:rip .6s ease-out forwards;pointer-events:none}\n@keyframes rip{to{transform:scale(2.6);opacity:0}}\n\n/* tables */\n.tablewrap{overflow-x:auto}\ntable{width:100%;border-collapse:collapse;font-size:13px}\nth{text-align:left;font-size:11px;font-weight:600;color:var(--mut);text-transform:uppercase;letter-spacing:.8px;padding:8px 6px;border-bottom:1px solid var(--line)}\ntd{padding:9px 6px;border-bottom:1px solid #1d1338;vertical-align:middle;word-break:break-word}\ntbody tr{animation:rowIn .4s var(--ease) both}\n@keyframes rowIn{from{opacity:0;transform:translateX(-6px)}to{opacity:1;transform:none}}\n\n/* my keys dropdown */\n.mykeys-menu{display:none;background:#0c0719;border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:12px;box-shadow:0 14px 32px rgba(0,0,0,.4)}\n.mykeys-menu.open{display:block;animation:pageIn .3s var(--ease)}\n.mykeys-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}\n.mykeys-actions{display:flex;gap:6px;flex-wrap:wrap}\n.mykeys-row{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:9px 0;border-bottom:1px solid #1d1338}\n.mykeys-value{font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all}\n.mykeys-empty{color:var(--mut);font-size:12px;padding:6px 0}\n\n/* toast */\n.toast{position:fixed;left:50%;bottom:18px;transform:translate(-50%,24px);opacity:0;background:#140c26;border:1px solid var(--acc);color:var(--txt);padding:10px 16px;border-radius:12px;font-size:13px;box-shadow:0 10px 30px rgba(0,0,0,.5);transition:opacity .35s var(--ease),transform .4s var(--ease);pointer-events:none;z-index:50;max-width:90vw}\n.toast.show{opacity:1;transform:translate(-50%,0)}\n@media(max-width:700px){.grid{grid-template-columns:1fr}.stats{grid-template-columns:1fr}}\n@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation:none!important;transition:none!important}}\n.pricebox{display:flex;gap:10px;margin:12px 0}\n.pricebox>div{flex:1;background:#0c0719;border:1px solid var(--line);border-radius:14px;padding:12px}\n.pricebox small{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:1px}\n.pricebox strong{display:block;font-size:22px;margin-top:4px;color:#fff}\n.keyrow{display:flex;justify-content:space-between;align-items:center;gap:10px;background:#0c0719;border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:8px 0}\n.keyrow .pn{font-size:12px;color:#b79cff;font-weight:600;margin-bottom:3px}\n.keyrow .mono{font-size:14px;color:#fff}\n.link{color:#b79cff;cursor:pointer;text-decoration:underline;text-underline-offset:3px}\n.link:hover{color:#fff}\n.pos{color:#4ade80;font-weight:600}\n.neg{color:#ff8ea0;font-weight:600}\n.genbtn{margin-top:4px}\n#genMsg{margin-top:12px}\n\ninput:disabled{opacity:.5;cursor:not-allowed}\n.combo{position:relative}\n.combobox{cursor:pointer}\n.combo-list{display:none;position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:30;max-height:240px;overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;touch-action:pan-y;background:#0c0719;border:1px solid var(--acc);border-radius:12px;box-shadow:0 14px 32px rgba(0,0,0,.55)}\n.combo-list.open{display:block}\n.combo-item{padding:11px 12px;cursor:pointer;border-bottom:1px solid #1d1338}\n.combo-item:last-child{border-bottom:0}\n.combo-item:hover{background:#1d1338}\n.combo-empty{padding:11px 12px;color:var(--mut)}\n.totalsmall{border:1px solid var(--line);background:#0c0719;border-radius:10px;padding:10px 14px;color:var(--mut);font-size:13px;white-space:nowrap}\n.totalsmall b{color:#fff;font-size:16px;margin-left:6px}\n.genbtn{margin-top:12px}\n.switch{display:inline-flex;align-items:center;gap:8px;font:inherit;font-size:12px;font-weight:600;padding:6px 8px 6px 12px;border-radius:999px;border:1px solid var(--line);background:#0c0719;color:var(--mut);cursor:pointer}\n.switch b{color:var(--txt)}\n.switch i{width:34px;height:20px;border-radius:999px;background:#2a1c4a;position:relative;transition:background .25s}\n.switch i::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .25s var(--ease)}\n.switch.on{border-color:var(--red)}\n.switch.on i{background:var(--red)}\n.switch.on i::after{transform:translateX(14px)}\n.maint{position:fixed;inset:0;z-index:40;display:none;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;background:radial-gradient(ellipse at 50% 0,#24124a 0,#0a0614 60%)}\n.maint.show{display:flex}\n.maint .big{font-size:64px;margin-bottom:10px}\n.maint h1{font-size:26px;margin-bottom:8px}\n.maint p{max-width:340px;color:var(--mut);margin:0 0 20px}\n\n/* ===== PREMIUM THEME (matches reference screenshot) ===== */\n:root{--bg:#07040f;--acc:#8b5cf6;--acc2:#6d28d9;--line:rgba(139,92,246,.28);--mut:#8f84b4;--txt:#f1ecff}\nhtml,body{font-family:Rajdhani,Roboto,"Segoe UI",system-ui,-apple-system,sans-serif;font-size:15px;font-weight:500;\nbackground:\n radial-gradient(ellipse 85% 38% at 50% 105%,rgba(124,58,237,.34),transparent 70%),\n radial-gradient(ellipse 75% 30% at 50% -5%,rgba(139,92,246,.20),transparent 70%),\n linear-gradient(rgba(139,92,246,.055) 1px,transparent 1px) 0 0/34px 34px,\n linear-gradient(90deg,rgba(139,92,246,.055) 1px,transparent 1px) 0 0/34px 34px,\n #07040f;background-attachment:fixed;-webkit-font-smoothing:antialiased}\nh1,h2,.btn,button,th{font-family:inherit}\nh2{font-size:16px;font-weight:700;letter-spacing:.3px;margin:0 0 14px;color:#fff}\n.wrap{max-width:1000px;padding:0 14px 40px}\n\n/* top bar */\nheader.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:nowrap;\nmargin:0 -14px 16px;padding:12px 14px;background:rgba(8,4,17,.86);-webkit-backdrop-filter:blur(16px);backdrop-filter:blur(16px);\nborder-bottom:1px solid rgba(139,92,246,.22)}\n.brandbox{display:flex;align-items:center;gap:12px;min-width:0}\n.logo-tile{flex:0 0 auto;width:48px;height:48px;border-radius:15px;display:grid;place-items:center;color:#fff;\nbackground:linear-gradient(145deg,#b45cff 0%,#7c3aed 55%,#5b21b6 100%);box-shadow:0 8px 22px rgba(139,92,246,.45),inset 0 1px 0 rgba(255,255,255,.3)}\n.brandtxt{min-width:0;line-height:1.15}\n.brand-title{font-size:18px;font-weight:700;color:#fff;letter-spacing:.2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}\n.brand-sub{font-size:11px;font-weight:600;letter-spacing:3px;color:#9a8fc2;text-transform:uppercase;margin-top:3px;white-space:nowrap}\n.balance-pill{flex:0 0 auto;padding:7px 15px;border-radius:999px;font-size:14px;font-weight:700;color:#fff;\nbackground:linear-gradient(145deg,rgba(91,33,182,.55),rgba(46,16,101,.75));border:1px solid rgba(167,139,250,.55);box-shadow:0 0 18px rgba(139,92,246,.25)}\n.balance-pill b{color:#fff}\n.settings-trigger{flex:0 0 auto;width:48px;height:48px;border-radius:15px;border:1px solid rgba(167,139,250,.5);\nbackground:linear-gradient(145deg,rgba(40,22,76,.9),rgba(16,9,32,.95));color:#eee4ff;box-shadow:0 6px 18px rgba(0,0,0,.35)}\n.settings-trigger:hover{border-color:#a78bfa;background:linear-gradient(145deg,rgba(58,30,108,.95),rgba(22,12,44,.95))}\n\n/* panels like the reference */\n.panel{position:relative;border-radius:18px;padding:18px 16px 18px;\nbackground:radial-gradient(110% 80% at 0% 0%,rgba(139,92,246,.20),transparent 48%),linear-gradient(180deg,#0d0818,#06030c);\nborder:1px solid rgba(139,92,246,.40);box-shadow:inset 0 1px 0 rgba(255,255,255,.04),0 18px 40px rgba(0,0,0,.45)}\n.panel:hover{border-color:rgba(167,139,250,.6);box-shadow:inset 0 1px 0 rgba(255,255,255,.05),0 18px 44px rgba(0,0,0,.5)}\n.stat,.pricebox>div,.keyrow,.ticket,.notice{background:rgba(0,0,0,.45);border-color:rgba(139,92,246,.25)}\n.field{margin-bottom:14px}\n.field label{font-size:14px;font-weight:500;color:#9b90c0;margin-bottom:7px}\n\n/* inputs */\ninput,select,textarea{font-size:15px;font-weight:500;background-color:#000;border:1px solid rgba(139,92,246,.16);border-radius:14px;padding:13px 16px;color:#f1ecff}\ninput::placeholder,textarea::placeholder{color:#8f84b4;opacity:1}\ninput:focus,select:focus,textarea:focus{border-color:#8b5cf6;box-shadow:0 0 0 3px rgba(139,92,246,.22)}\nselect{-webkit-appearance:none;appearance:none;padding-right:42px;\nbackground-image:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'16\' height=\'16\' viewBox=\'0 0 24 24\' fill=\'none\' stroke=\'%23d9ccff\' stroke-width=\'2.4\' stroke-linecap=\'round\' stroke-linejoin=\'round\'%3E%3Cpath d=\'m6 9 6 6 6-6\'/%3E%3C/svg%3E");\nbackground-repeat:no-repeat;background-position:right 15px center;background-size:16px}\ninput[type=file]{padding:10px 12px}\n.combo input{padding-right:42px}\n.combo::after{content:"";position:absolute;right:15px;top:0;bottom:0;width:16px;pointer-events:none;\nbackground:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'16\' height=\'16\' viewBox=\'0 0 24 24\' fill=\'none\' stroke=\'%23d9ccff\' stroke-width=\'2.4\' stroke-linecap=\'round\' stroke-linejoin=\'round\'%3E%3Cpath d=\'m6 9 6 6 6-6\'/%3E%3C/svg%3E") center/16px no-repeat}\n.combo-list{background:#07040f;border:1px solid rgba(139,92,246,.6);border-radius:14px}\n.combo-item{padding:13px 16px;border-bottom:1px solid rgba(139,92,246,.12)}\n.combo-item:hover{background:rgba(139,92,246,.16)}\n\n/* buttons */\n.btn{font-size:14px;font-weight:700;letter-spacing:.3px;border-radius:14px;padding:11px 16px;background:rgba(20,12,38,.9);border:1px solid rgba(139,92,246,.3)}\n.btn.primary{background:linear-gradient(100deg,#5b2bb3 0%,#7c3aed 55%,#9a6bf0 100%);border:0;color:#fff;box-shadow:0 10px 26px rgba(124,58,237,.38),inset 0 1px 0 rgba(255,255,255,.22)}\n.btn.primary:hover{box-shadow:0 12px 32px rgba(139,92,246,.55),inset 0 1px 0 rgba(255,255,255,.25)}\n.btn:disabled,.btn.primary:disabled{opacity:.55;cursor:not-allowed;transform:none;filter:none;box-shadow:none}\n.btn.wide{padding:15px 16px;font-size:16px;margin-top:10px}\n.genbtn{margin-top:18px}\n.btn.danger{background:rgba(255,59,92,.08);border-color:rgba(255,59,92,.35)}\n\n/* key generator page */\n#generator{max-width:640px;margin-left:auto;margin-right:auto}\n.qty-row{display:flex;gap:12px;align-items:center}\n.qty-row input{width:92px;text-align:left}\n.qty-row .totalsmall{flex:1;text-align:right;background:rgba(0,0,0,.45);border-color:rgba(139,92,246,.25);border-radius:14px;padding:12px 16px}\n\n/* tables */\nth{color:#9b90c0;border-bottom:1px solid rgba(139,92,246,.25)}\ntd{border-bottom:1px solid rgba(139,92,246,.1)}\n\n/* ===== slide-in menu ===== */\n.settings-backdrop{background:rgba(3,1,8,.7);-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px)}\n.settings-menu{left:auto;right:0;width:min(340px,90vw);padding:18px 14px 28px;\nbackground:radial-gradient(120% 50% at 100% 0%,rgba(139,92,246,.26),transparent 60%),linear-gradient(180deg,#130a24,#06030d);\nborder-left:1px solid rgba(139,92,246,.4);border-right:0;box-shadow:-20px 0 60px rgba(0,0,0,.65);transform:translateX(105%)}\n.settings-menu.open{transform:none}\n.drawer-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px}\n.drawer-user{display:flex;align-items:center;gap:12px;min-width:0}\n.avatar{flex:0 0 auto;width:46px;height:46px;border-radius:15px;display:grid;place-items:center;font-size:20px;font-weight:700;color:#fff;\nbackground:linear-gradient(145deg,#b45cff,#6d28d9);box-shadow:0 6px 18px rgba(139,92,246,.4)}\n.drawer-user b{display:block;font-size:16px;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:170px}\n.role-badge{display:inline-block;margin-top:3px;font-size:10px;font-weight:700;letter-spacing:2px;padding:2px 9px;border-radius:999px;\ncolor:#e6d9ff;background:rgba(139,92,246,.22);border:1px solid rgba(167,139,250,.45)}\n.drawer-close{flex:0 0 auto;width:40px;height:40px;border-radius:12px;border:1px solid rgba(167,139,250,.35);background:rgba(20,12,38,.8);color:#e6d9ff;display:grid;place-items:center;cursor:pointer;padding:0}\n.drawer-balance{display:flex;align-items:center;justify-content:space-between;padding:13px 16px;border-radius:16px;margin-bottom:6px;\nbackground:linear-gradient(120deg,rgba(91,33,182,.5),rgba(30,12,66,.7));border:1px solid rgba(167,139,250,.4);color:#cfc2f2;font-size:14px}\n.drawer-balance b{color:#fff;font-size:19px}\n.settings-menu .drawer-section{font-size:11px;font-weight:700;letter-spacing:2.4px;color:#7d70a8;margin:18px 6px 6px}\n.settings-menu .mi{display:flex;align-items:center;gap:13px;width:100%;margin:3px 0;padding:12px 13px;border:1px solid transparent;border-radius:14px;\nbackground:transparent;color:#d8cef4;font:inherit;font-size:15px;font-weight:600;text-align:left;cursor:pointer;transition:background .2s,border-color .2s,transform .15s}\n.settings-menu .mi svg{flex:0 0 auto;color:#a78bfa}\n.settings-menu .mi span{flex:1}\n.settings-menu .mi:hover{background:rgba(139,92,246,.13);border-color:rgba(139,92,246,.3)}\n.settings-menu .mi:active{transform:scale(.98)}\n.settings-menu .mi.active{background:linear-gradient(100deg,#5b2bb3,#8b5cf6);border-color:transparent;color:#fff;box-shadow:0 8px 22px rgba(124,58,237,.4)}\n.settings-menu .mi.active svg{color:#fff}\n.settings-menu .mi .state{font-style:normal;font-size:12px;color:#9b90c0;margin-right:2px}\n.settings-menu .mi .tog{flex:0 0 auto;width:38px;height:22px;border-radius:999px;background:#2a1c4a;position:relative;transition:background .25s}\n.settings-menu .mi .tog::after{content:"";position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .25s var(--ease)}\n.settings-menu .mi.on .tog{background:var(--red)}\n.settings-menu .mi.on .tog::after{transform:translateX(16px)}\n.settings-menu .mi.on .state b{color:#ff8ea0}\n.settings-menu .mi.logout{margin-top:18px;color:#ff9db0;background:rgba(255,59,92,.07);border-color:rgba(255,59,92,.3)}\n.settings-menu .mi.logout svg{color:#ff8ea0}\n.settings-menu .mi.logout:hover{background:rgba(255,59,92,.16)}\nfooter{color:#5b5080}\n\n/* fixes */\n.settings-menu .drawer-close{display:grid;place-items:center;width:40px;height:40px;margin:0;padding:0;flex:0 0 auto;text-align:center}\n.brand-sub{letter-spacing:2.4px}\n@media(max-width:400px){.brand-sub{font-size:10px;letter-spacing:1.8px}.brand-title{font-size:17px}.logo-tile{width:44px;height:44px}.settings-trigger{width:44px;height:44px}.brandbox{gap:10px}.balance-pill{padding:6px 12px}}\n\n/* ===== v3: currency, wallet, analytics, discord ===== */\n.cur-wrap{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:8px 2px 2px;color:#9b90c0;font-size:14px}\n.settings-menu .cur-seg{display:inline-flex;padding:3px;border-radius:12px;background:rgba(0,0,0,.5);border:1px solid rgba(139,92,246,.3)}\n.settings-menu .cur-seg button{display:block;width:auto;margin:0;padding:7px 14px;border:0;border-radius:9px;background:transparent;color:#a99dd0;font:inherit;font-size:13px;font-weight:700;letter-spacing:.4px;cursor:pointer}\n.settings-menu .cur-seg button.on{background:linear-gradient(100deg,#5b2bb3,#8b5cf6);color:#fff;box-shadow:0 4px 14px rgba(124,58,237,.45)}\n.balance-pill{cursor:pointer}\n.center{text-align:center}\n.hint{font-size:12px;color:#8f84b4;margin-top:6px}\n\n/* wallet */\n.wallet-hero{position:relative;overflow:hidden;border-radius:22px;padding:20px 18px 16px;margin-bottom:14px;color:#fff;\nbackground:radial-gradient(120% 120% at 100% 0%,rgba(196,132,252,.55),transparent 55%),linear-gradient(135deg,#4c1d95 0%,#6d28d9 55%,#2e1065 100%);\nborder:1px solid rgba(196,167,255,.45);box-shadow:0 18px 44px rgba(91,33,182,.45),inset 0 1px 0 rgba(255,255,255,.2)}\n.wallet-hero::after{content:"";position:absolute;right:-40px;bottom:-60px;width:180px;height:180px;border-radius:50%;border:28px solid rgba(255,255,255,.06);pointer-events:none}\n.wh-row{display:flex;justify-content:space-between;align-items:center}\n.wh-label{font-size:13px;letter-spacing:2px;text-transform:uppercase;color:#e4d7ff;font-weight:600}\n.wh-badge{font-size:11px;font-weight:700;letter-spacing:1.5px;padding:3px 10px;border-radius:999px;background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.3)}\n.wh-amt{font-size:38px;font-weight:700;letter-spacing:.5px;margin:8px 0 14px;line-height:1.1;word-break:break-word}\n.wh-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;position:relative;z-index:1}\n.wh-stats>div{background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:9px 10px}\n.wh-stats small{display:block;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#d9c9ff}\n.wh-stats b{display:block;font-size:15px;margin-top:2px;word-break:break-word}\n.pay-info{border-radius:16px;padding:12px 14px;margin-bottom:16px;background:rgba(139,92,246,.09);border:1px dashed rgba(167,139,250,.5)}\n.pi-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;letter-spacing:2px;text-transform:uppercase;color:#b9a6ee;font-weight:700}\n.pi-body{white-space:pre-line;color:#efe9ff;font-size:15px;line-height:1.5;word-break:break-word}\n.mini{font:inherit;font-size:12px;font-weight:700;padding:5px 12px;border-radius:999px;border:1px solid rgba(167,139,250,.5);background:rgba(139,92,246,.18);color:#e9ddff;cursor:pointer;letter-spacing:.5px}\n.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}\n.chip{font:inherit;font-size:14px;font-weight:700;padding:9px 14px;border-radius:999px;border:1px solid rgba(139,92,246,.35);background:rgba(0,0,0,.45);color:#cfc4ee;cursor:pointer;transition:all .2s}\n.chip:hover{border-color:#a78bfa;color:#fff}\n.chip.on{background:linear-gradient(100deg,#5b2bb3,#8b5cf6);border-color:transparent;color:#fff;box-shadow:0 6px 16px rgba(124,58,237,.4)}\n.amt-input{font-size:24px;font-weight:700;padding:14px 16px}\n.drop{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;min-height:120px;padding:16px;text-align:center;cursor:pointer;position:relative;overflow:hidden;\nborder-radius:16px;border:1.5px dashed rgba(167,139,250,.55);background:rgba(0,0,0,.4);color:#b9a6ee;transition:border-color .2s,background .2s}\n.drop:hover{border-color:#c4a7ff;background:rgba(139,92,246,.1)}\n.drop input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%;padding:0}\n.drop svg{color:#a78bfa}\n.drop b{color:#fff;font-size:15px;display:block}\n.drop small{color:#8f84b4;display:block}\n.drop img{display:none;max-height:150px;max-width:100%;border-radius:12px;border:1px solid rgba(167,139,250,.4)}\n.drop.has img{display:block}.drop.has .drop-t{display:none}\n.tcard{border-radius:16px;padding:13px 14px;margin:10px 0;background:rgba(0,0,0,.42);border:1px solid rgba(139,92,246,.22);border-left:4px solid #8b5cf6}\n.tcard.st-pending{border-left-color:#f59e0b}.tcard.st-approved{border-left-color:#22c55e}.tcard.st-rejected{border-left-color:#ff3b5c}\n.tc-top{display:flex;align-items:center;gap:12px}\n.tc-av{flex:0 0 auto;width:40px;height:40px;border-radius:13px;display:grid;place-items:center;font-weight:700;color:#fff;background:linear-gradient(145deg,#b45cff,#6d28d9)}\n.tc-main{flex:1;min-width:0}.tc-main b{display:block;color:#fff;font-size:16px;word-break:break-word}\n.tc-amt{font-size:18px;font-weight:700;color:#fff;text-align:right;white-space:nowrap}\n.badge{display:inline-block;font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;padding:3px 10px;border-radius:999px}\n.badge.pending{background:rgba(245,158,11,.15);color:#fbbf24;border:1px solid rgba(245,158,11,.45)}\n.badge.approved{background:rgba(34,197,94,.14);color:#4ade80;border:1px solid rgba(34,197,94,.45)}\n.badge.rejected{background:rgba(255,59,92,.14);color:#ff8ea0;border:1px solid rgba(255,59,92,.45)}\n.tc-meta{margin-top:8px;font-size:13px;color:#a99dd0;word-break:break-word}\n.tc-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}\n.tc-actions .btn{flex:1;min-width:110px;padding:10px 12px}\n.sec-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}\n.sec-head h2{margin:0}\n.count-dot{display:inline-grid;place-items:center;min-width:22px;height:22px;padding:0 6px;border-radius:999px;background:#f59e0b;color:#1a1000;font-size:12px;font-weight:700;margin-left:8px}\n\n/* analytics */\n.range{display:flex;gap:6px;flex-wrap:wrap}\n.range .chip{margin:0;padding:7px 12px;font-size:13px}\n.an-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-bottom:12px}\n.an-card{border-radius:16px;padding:13px 14px;background:radial-gradient(100% 90% at 0% 0%,rgba(139,92,246,.2),transparent 55%),linear-gradient(180deg,#0d0818,#06030c);border:1px solid rgba(139,92,246,.35)}\n.an-card small{display:block;font-size:11px;letter-spacing:1.4px;text-transform:uppercase;color:#9b90c0;font-weight:600}\n.an-card b{display:block;font-size:21px;color:#fff;margin-top:3px;word-break:break-word}\n.an-card span{display:block;font-size:12px;color:#8f84b4;margin-top:2px}\n.an-card.good b{color:#4ade80}.an-card.warn b{color:#fbbf24}\n#anBody.loading{opacity:.5;transition:opacity .2s}\n.chart-cap{font-size:14px;color:#cfc4ee;min-height:22px;margin:2px 0 8px}\n.chart-cap b{color:#fff}\nsvg.chart{width:100%;height:auto;display:block;overflow:visible}\nsvg.chart .bar{fill:url(#barg);cursor:pointer;transition:opacity .15s}\nsvg.chart .bar:hover,svg.chart .bar.sel{fill:#c4a7ff}\nsvg.chart text{fill:#8f84b4;font-size:9px;font-family:inherit}\nsvg.chart line{stroke:rgba(139,92,246,.18);stroke-width:1}\n.hbar{margin:11px 0}\n.hbar-top{display:flex;justify-content:space-between;gap:10px;font-size:14px;color:#efe9ff}\n.hbar-top span:last-child{color:#cfc4ee;white-space:nowrap}\n.hbar-track{height:9px;border-radius:999px;background:rgba(139,92,246,.14);margin-top:5px;overflow:hidden}\n.hbar-fill{height:100%;border-radius:999px;background:linear-gradient(90deg,#5b2bb3,#a78bfa)}\n.feed-item{display:flex;gap:11px;align-items:flex-start;padding:10px 0;border-bottom:1px solid rgba(139,92,246,.12)}\n.feed-item:last-child{border-bottom:0}\n.feed-ic{flex:0 0 auto;width:34px;height:34px;border-radius:11px;display:grid;place-items:center;font-size:16px;background:rgba(139,92,246,.16);border:1px solid rgba(139,92,246,.3)}\n.feed-main{flex:1;min-width:0;font-size:14px;color:#efe9ff;word-break:break-word}\n.feed-main small{display:block;color:#8f84b4;font-size:12px}\n.feed-amt{font-weight:700;white-space:nowrap;font-size:14px}\n.online-chip{display:inline-flex;align-items:center;gap:7px;padding:6px 12px;margin:4px 6px 0 0;border-radius:999px;font-size:14px;color:#dff7e7;background:rgba(34,197,94,.1);border:1px solid rgba(34,197,94,.4)}\n.online-chip::before{content:"";width:8px;height:8px;border-radius:50%;background:#22c55e;box-shadow:0 0 8px #22c55e}\n@media(min-width:760px){.an-grid{grid-template-columns:repeat(4,1fr)}}\n.hook-row{margin-bottom:16px}\n.hook-row .btn{margin-top:8px}\n</style></head>\n<body>\n<section class="login-screen" id="loginScreen"><div class="login-card">\n<div class="eyebrow">FREE FIRE • RESELLER PORTAL</div>\n<h1 style="margin:8px 0 16px;font-size:20px;letter-spacing:.5px">RESELLER DASHBOARD LOGIN</h1>\n<form id="loginForm">\n<div class="field"><label>Username</label><input id="loginName" autocomplete="username" required placeholder="Username"></div>\n<div class="field"><label>Password</label><input id="loginPass" type="password" autocomplete="current-password" required placeholder="Password"></div>\n<button class="btn primary wide" id="loginSubmit" type="submit" style="letter-spacing:1px">SIGN IN →</button>\n<div class="login-loading" id="loginLoading" role="status" aria-live="polite"><span class="login-spinner" aria-hidden="true"></span><span>PLEASE WAIT...</span></div>\n</form>\n<div class="login-hint">&copy; ShadowXcheatZz</div>\n</div></section>\n\n<div class="app" id="app" style="display:none"><div class="wrap">\n<header class="topbar">\n<div class="brandbox"><div class="logo-tile"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12l4 6-10 13L2 9Z"/><path d="M11 3 8 9l4 13 4-13-3-6"/><path d="M2 9h20"/></svg></div><div class="brandtxt"><div class="brand-title" id="panelTitle">Seller Panel</div><div class="brand-sub">Premium License</div></div></div>\n<div class="headright" style="flex-wrap:nowrap">\n<div class="balance-pill" title="Wallet" onclick="if(current&&current.role===\'reseller\')showPage(\'topup\')"><b id="balance">Rs 0</b></div>\n<button class="settings-trigger" id="settingsToggle" type="button" aria-label="Open menu" title="Menu" onclick="toggleSettingsMenu()"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>\n</div>\n</header>\n\n<div class="mykeys-menu" id="myKeysMenu">\n<div class="mykeys-head"><b>My keys</b><div class="mykeys-actions"><button class="btn primary" onclick="copyAllMyKeys()">Copy all</button><button class="btn" onclick="toggleMyKeysMenu(false)">Close</button></div></div>\n<div id="myKeysDropdownList"></div>\n</div>\n\n<div class="settings-backdrop" id="settingsBackdrop" onclick="toggleSettingsMenu(false)"></div>\n<aside class="settings-menu" id="settingsMenu" aria-label="Dashboard menu">\n<div class="drawer-head"><div class="drawer-user"><div class="avatar" id="drawerAvatar">S</div><div><b id="drawerName">—</b><span class="role-badge" id="drawerRole">RESELLER</span></div></div><button class="drawer-close" type="button" aria-label="Close menu" onclick="toggleSettingsMenu(false)"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>\n<div class="drawer-balance"><span>Wallet balance</span><b id="drawerBalance">Rs 0</b></div>\n<div class="cur-wrap"><span>Currency</span><div class="cur-seg"><button type="button" data-cur="LKR">Rs · LKR</button><button type="button" data-cur="USD">$ · USD</button></div></div>\n<div class="drawer-section">Main</div>\n<button class="mi "  data-page="generator"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg><span>Generate Keys</span></button>\n<button class="mi " id="myKeysSettingsBtn" data-page="keys"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5"/></svg><span data-res="My Keys" data-adm="All Sold Keys">My Keys</span></button>\n<button class="mi " data-page="vps"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><path d="M7 7h.01M7 17h.01"/></svg><span>VPS</span></button><div class="drawer-section">Wallet &amp; Help</div>\n<button class="mi "  data-page="topup"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/></svg><span data-res="Wallet / Top Up" data-adm="Top-up Requests">Wallet / Top Up</span></button>\n<button class="mi "  data-page="support"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg><span data-res="Customer Support" data-adm="Support Inbox">Customer Support</span></button>\n<button class="mi "  data-page="downloads"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/></svg><span data-res="Downloads" data-adm="Manage Downloads">Downloads</span></button>\n<button class="mi"  data-page="account"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg><span>Change Password</span></button>\n<div class="drawer-section staff-only">Admin controls</div>\n<button class="mi admin-only" data-page="analytics"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18"/><path d="M7 15v3"/><path d="M12 9v9"/><path d="M17 5v13"/></svg><span>Analytics</span></button>\n<button class="mi admin-only" data-page="discord"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg><span>Discord Alerts</span></button>\n<button class="mi admin-only"  data-page="transactions"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m8 3-4 4 4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/></svg><span>Transactions</span></button>\n<button class="mi staff-only"  data-page="stock"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"/><path d="M12 22V12"/><path d="m3.3 7 8.7 5 8.7-5"/></svg><span>Stock &amp; Products</span></button>\n<button class="mi staff-only"  data-page="admin"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/></svg><span>Admins, Resellers &amp; Pricing</span></button>\n<button class="mi admin-only"  data-page="backup"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/></svg><span>Backup / Restore</span></button>\n<div class="drawer-section admin-only">System</div>\n<button class="mi admin-only" id="maintSwitch" type="button" onclick="toggleMaintenance()"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg><span>Maintenance</span><em class="state"><b id="maintState">OFF</b></em><i class="tog"></i></button>\n<button class="mi logout" type="button" onclick="logout()"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/></svg><span>Logout</span></button>\n</aside>\n\n<section class="page active" id="generator">\n<div class="panel">\n<h2>Key Generator</h2>\n<div class="field"><label>Product</label><div class="combo"><input id="productBox" class="combobox" placeholder="Select product" autocomplete="off"><div class="combo-list" id="productList"></div></div></div>\n<div class="field"><label>Subscription type</label><div class="combo"><input id="durationBox" class="combobox" placeholder="Select product first" autocomplete="off" disabled><div class="combo-list" id="durationList"></div></div></div>\n<div class="field" style="margin-bottom:0"><label>Quantity</label>\n<div class="qty-row"><input id="quantity" type="number" min="1" max="20" value="1"><div class="totalsmall">Total <b id="totalSmall">—</b></div></div></div>\n<button class="btn primary wide genbtn" id="genBtn" onclick="assignKeys()">Generate Keys</button>\n<div class="notice" id="genMsg" style="display:none"></div>\n</div>\n<div class="panel hidden" id="purchasedPanel">\n<div class="mykeys-head"><h2 style="margin:0">Keys from this purchase</h2><div class="mykeys-actions"><button class="btn primary" onclick="copyPurchased()">Copy all</button></div></div>\n<div id="purchasedList"></div>\n</div>\n</section>\n\n<section class="page" id="keys">\n<div class="panel">\n<div class="mykeys-head"><h2 style="margin:0" id="keysTitle">My Keys</h2><div class="mykeys-actions"><button class="btn primary" onclick="copyAllKeysPage()">Copy all</button></div></div>\n<div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Key</th><th>Owner</th><th>Date</th><th></th></tr></thead>\n<tbody id="myKeys"></tbody></table></div>\n</div>\n</section>\n\n<section class="page" id="transactions">\n<div class="panel">\n<div class="mykeys-head">\n<div><h2 style="margin:0" id="txTitle">All transactions</h2><div class="muted" id="txSummary"></div></div>\n<div class="mykeys-actions"><button class="btn" onclick="filterTx(\'\')">Show all</button></div>\n</div>\n<div class="tablewrap"><table><thead><tr><th>Time</th><th>Account</th><th>Type</th><th>Product</th><th>Duration</th><th>Qty</th><th>Amount</th><th>By</th><th>Balance</th></tr></thead>\n<tbody id="txRows"></tbody></table></div>\n</div>\n</section>\n\n<section class="page" id="stock">\n<div class="grid">\n<div class="panel" data-perm="keys">\n<h2>Add keys to stock</h2>\n<div class="field"><label>Product</label><select id="stockProduct"></select></div>\n<div class="field"><label>Subscription</label><select id="stockDuration"></select></div>\n<div class="field"><label>Keys (one per line)</label><textarea id="stockInput"></textarea></div>\n<button class="btn primary wide" onclick="addStock()">Add to stock</button>\n<div class="stats" style="margin-top:12px">\n<div class="stat"><small>Total</small><strong id="totalStock">0</strong></div>\n<div class="stat"><small>Sold</small><strong id="assignedStock">0</strong></div>\n<div class="stat"><small>Available</small><strong id="availableStock">0</strong></div>\n</div>\n</div>\n<div class="panel"><h2>Stock by product</h2><div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Count</th></tr></thead><tbody id="stockRows"></tbody></table></div></div>\n</div>\n</section>\n\n<section class="page" id="admin">\n<div class="panel" data-perm="products"><h2>Products</h2>\n<div class="field"><label>New product name</label><div style="display:flex;gap:8px"><input id="newProdName" style="flex:1" placeholder="Product name"><button class="btn primary" onclick="addProduct()">Add</button></div></div>\n<div class="tablewrap"><table><thead><tr><th>Name (change and press Enter)</th><th></th></tr></thead><tbody id="prodAdminRows"></tbody></table></div>\n</div>\n\n<div class="panel" data-perm="subs"><h2>Product subscriptions &amp; prices</h2>\n<div class="notice">Every product has its own subscriptions and prices. Pick a product, then add any time (hours, days, months...) with its price. Another product can have different times and different prices.</div>\n<div class="field"><label>Product</label><select id="ppProduct"></select></div>\n<div class="field"><label data-curlabel="Add subscription (time + unit + price in %c)">Add subscription (time + unit + price)</label>\n<div style="display:flex;gap:8px;flex-wrap:wrap"><input id="newDurAmt" type="number" min="1" max="9999" value="1" style="flex:1;min-width:70px"><select id="newDurUnit" style="flex:1;min-width:90px"></select><input id="ppPrice" type="number" min="0" step="0.01" placeholder="Price" style="flex:1;min-width:90px"></div><div class="muted" id="ppPricePreview" style="margin-top:6px"></div></div>\n<button class="btn primary wide" onclick="addProductSub()">Add subscription</button>\n<div class="tablewrap" style="margin-top:12px"><table><thead><tr><th>Subscription</th><th data-curlabel="Price (%c) - change and press Enter">Price - change and press Enter</th><th></th></tr></thead><tbody id="ppRows"></tbody></table></div>\n</div>\n\n<div class="panel hidden" id="resellerDetail"></div>\n<div class="panel" data-perm="resellers"><h2>Accounts</h2>\n<div class="stats">\n<div class="stat"><small>Logins</small><strong id="resellerCount">0</strong></div>\n<div class="stat"><small>Total balance</small><strong id="resellerCoins">Rs 0</strong></div>\n<div class="stat"><small>Stock</small><strong id="adminStockCount">0</strong></div>\n</div>\n<div class="tablewrap"><table><thead><tr><th>Username (click to open details)</th><th>Balance</th><th></th></tr></thead><tbody id="resellerRows"></tbody></table></div>\n</div>\n\n<div class="grid">\n<div class="panel" data-perm="resellers"><h2>Create reseller login</h2>\n<div class="field"><label>Username</label><input id="newResellerName"></div>\n<div class="field"><label>Password</label><input id="newResellerPass" type="password"></div>\n<div class="field"><label data-curlabel="Starting balance (%c)">Starting balance</label><input id="newResellerCoins" type="number" min="0" step="0.01" value="0"></div>\n<button class="btn primary wide" onclick="createReseller()">Create login</button>\n</div>\n<div class="panel" data-perm="balance"><h2>Add / remove balance</h2>\n<div class="field"><label>Account</label><select id="coinReseller"></select></div>\n<div class="field"><label data-curlabel="Amount (%c)">Amount</label><input id="coinAmount" type="number" min="0.01" step="0.01"></div>\n<div class="field"><label>Note (optional)</label><input id="coinNote" placeholder="e.g. Bank transfer"></div>\n<div style="display:flex;gap:8px"><button class="btn primary" style="flex:1" onclick="changeCoins(\'add\')">Add</button><button class="btn danger" style="flex:1" onclick="changeCoins(\'remove\')">Remove</button></div>\n</div>\n</div>\n\n<div class="grid">\n<div class="panel" data-perm="prices"><h2>Individual pricing</h2>\n<div class="field"><label>Reseller</label><select id="priceReseller"></select></div>\n<div class="field"><label>Product</label><select id="priceProduct"></select></div>\n<div class="field"><label>Subscription</label><select id="priceDurationAdmin"></select></div>\n<div class="field"><label data-curlabel="Product price (%c)">Product price</label><div style="display:flex;gap:8px"><input id="priceAmount" type="number" min="0" step="0.01" placeholder="Enter price"></div><div class="muted" id="priceAmountPreview" style="margin-top:6px"></div></div>\n<button class="btn primary wide" onclick="saveIndividualPrice()">Save price</button>\n<div class="notice" id="priceList"></div>\n</div>\n<div class="panel admin-only"><h2>Admin account</h2>\n<div class="field"><label>Username</label><input id="accName"></div>\n<div class="field"><label>Current password</label><input id="accCur" type="password"></div>\n<div class="field"><label>New password (optional)</label><input id="accNew" type="password"></div>\n<button class="btn primary wide" onclick="saveAccount()">Save account</button>\n<div class="muted" id="accMsg" style="margin-top:8px"></div>\n</div>\n</div>\n\n<div class="grid">\n<div class="panel admin-only"><h2>Create another admin login</h2>\n<div class="field"><label>Admin username</label><input id="newAdminName" maxlength="60"></div>\n<div class="field"><label>Role</label><select id="newAdminRole"><option value="admin">Admin (full access)</option><option value="financial">Financial admin (limited)</option></select></div><div class="field"><label>Password (at least 6 characters)</label><input id="newAdminPass" type="password"></div>\n<button class="btn primary wide" onclick="createAdmin()">Create admin</button>\n<div class="muted" id="adminCreateMsg" style="margin-top:8px"></div>\n</div>\n<div class="panel admin-only"><h2>Wallet and support settings</h2>\n<div class="field"><label>Payment instructions shown to resellers</label><textarea id="adminPaymentInstructions" placeholder="Bank account / eZ Cash details and payment instructions"></textarea></div>\n<div class="field"><label>Support email shown to resellers</label><input id="adminSupportEmail" type="email" placeholder="support@example.com"></div>\n<button class="btn primary wide" onclick="savePortalSettings()">Save settings</button>\n<div class="muted" id="portalSettingsMsg" style="margin-top:8px"></div>\n</div>\n</div>\n<div class="panel admin-only"><h2>Financial admin permissions</h2><div class="notice">Choose what financial admins can do. Full admins always have access to everything.</div><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-products" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Products: add, rename, delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-subs" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Subscriptions &amp; prices: add, edit, delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-keys" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Keys: add to stock</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-resellers" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Reseller logins: create and delete</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-balance" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Reseller balances: add / remove</label><label style="display:flex;align-items:center;gap:10px;margin:10px 0"><input type="checkbox" id="fp-prices" style="width:auto;margin:0" onchange="this.dataset.dirty=1"> Individual reseller pricing</label><button class="btn primary wide" type="button" onclick="saveFinPerms()">Save permissions</button></div><div class="panel admin-only"><h2>Admin accounts</h2><div id="adminUsersRows"></div></div>\n</section>\n\n<section class="page" id="backup">\n<div class="panel"><h2>Backup</h2>\n<p class="muted" style="margin:0 0 12px">Download one file with all accounts, passwords, products, prices, stock, keys and transactions.</p>\n<button class="btn primary" onclick="downloadBackup()">Download backup</button>\n</div>\n<div class="panel"><h2>Restore</h2>\n<p class="muted" style="margin:0 0 12px">Choose a backup file. Its accounts, prices, stock and transactions are added back or updated.</p>\n<div class="field"><input type="file" id="restoreFile" accept="application/json,.json"></div>\n<button class="btn primary" onclick="restoreBackup()">Restore backup</button>\n<div class="muted" id="restoreMsg" style="margin-top:10px"></div>\n</div>\n</section>\n\n<section class="page" id="account">\n<div class="panel"><h2>Change my password</h2>\n<div class="field"><label>Current password</label><input id="myCurPass" type="password"></div>\n<div class="field"><label>New password (at least 6 characters)</label><input id="myNewPass" type="password"></div>\n<button class="btn primary wide" onclick="saveMyPassword()">Save password</button>\n<div class="muted" id="myPassMsg" style="margin-top:8px"></div>\n</div>\n</section>\n\n<section class="page" id="vps"><div class="vps-tabs"><button class="vps-tab active" type="button" data-vtab="buy" onclick="vpsTab(\'buy\')">Buy VPS</button><button class="vps-tab" type="button" data-vtab="panel" onclick="vpsTab(\'panel\')">VPS Panel</button><button class="vps-tab admin-only" type="button" data-vtab="manage" onclick="vpsTab(\'manage\')">Manage VPS</button></div><div id="vpsBuy"><div class="vps-grid" id="vpsPlans"></div><div class="panel" id="vpsForm" style="display:none"><h2 id="vpsFormTitle">Order VPS</h2><div class="field"><label>VPS username</label><input id="vpsUser" placeholder="e.g. myserver1"></div><div class="field"><label>VPS password</label><input id="vpsPass" type="password" placeholder="at least 6 characters"></div><div class="field"><label>How many months</label><select id="vpsMonths" onchange="vpsCalc()"><option value="1">1 month</option><option value="2">2 months</option><option value="3">3 months</option><option value="4">4 months</option><option value="5">5 months</option><option value="6">6 months</option><option value="7">7 months</option><option value="8">8 months</option><option value="9">9 months</option><option value="10">10 months</option><option value="11">11 months</option><option value="12">12 months</option></select></div><div class="field"><label>How many GB</label><input id="vpsGb" type="number" oninput="vpsCalc()"><div class="muted" id="vpsGbHint"></div></div><div class="vps-total">Total: <b id="vpsTotal">Rs 0</b></div><button class="btn primary wide" type="button" onclick="vpsSubmit()">Generate access</button></div></div><div id="vpsPanelTab" style="display:none"><div class="vps-grid" id="vpsMine"></div></div><div id="vpsManage" style="display:none"><div class="panel"><h2>Add VPS plan</h2><div class="field"><label>Plan name</label><input id="vpsPName" placeholder="VPS1"></div><div class="field"><label>Base GB</label><input id="vpsPGb" type="number" placeholder="1"></div><div class="field"><label>Price per month (Rs)</label><input id="vpsPPrice" type="number" placeholder="450"></div><div class="field"><label>Extra GB per month (Rs)</label><input id="vpsPExtra" type="number" placeholder="0"></div><div class="field"><label>CPU</label><input id="vpsPCpu" placeholder="1 CPU core"></div><div class="field"><label>Memory</label><input id="vpsPRam" placeholder="1 GB memory"></div><div class="field"><label>Disk</label><input id="vpsPDisk" placeholder="25 GB NVMe"></div><div class="field"><label>Bandwidth</label><input id="vpsPBw" placeholder="1 TB out data a month"></div><button class="btn primary wide" type="button" onclick="vpsAddPlan()">Save plan</button></div><div class="panel"><h2>VPS plans</h2><div id="vpsAdminPlans"></div></div><div class="panel"><h2>VPS panel link</h2><div class="field"><input id="vpsPanelUrlIn" placeholder="https://..."></div><button class="btn primary wide" type="button" onclick="vpsSaveUrl()">Save link</button></div><div class="panel"><h2>Customer VPS orders</h2><div id="vpsAdminOrders"></div></div></div></section>\n<section class="page" id="topup">\n<div class="reseller-only">\n<div class="wallet-hero">\n<div class="wh-row"><span class="wh-label">Wallet balance</span><span class="wh-badge" id="walletCurBadge">LKR</span></div>\n<div class="wh-amt" id="walletAmt">Rs 0</div>\n<div class="wh-stats"><div><small>Pending</small><b id="walletPending">Rs 0</b></div><div><small>Approved</small><b id="walletApproved">Rs 0</b></div><div><small>Keys bought</small><b id="walletKeys">0</b></div></div>\n</div>\n<div class="panel" id="topupRequestPanel">\n<h2>Add money to wallet</h2>\n<div class="pay-info"><div class="pi-head"><span>How to pay</span><button class="mini" type="button" onclick="copyPayInfo()">Copy</button></div><div class="pi-body" id="paymentInstructions">Admin payment instructions will appear here.</div></div>\n<div class="field"><label data-curlabel="Amount to add (%c)">Amount to add</label><input id="topupAmount" class="amt-input" type="number" inputmode="decimal" min="0" step="0.01" placeholder="0"><div class="chips" id="quickAmts"></div></div>\n<div class="field"><label>Payment method</label><div class="chips" id="methodChips" style="margin-top:0"><button type="button" class="chip on" data-m="Bank transfer">Bank transfer</button><button type="button" class="chip" data-m="eZ Cash">eZ Cash</button><button type="button" class="chip" data-m="mCash">mCash</button><button type="button" class="chip" data-m="Other">Other</button></div><input type="hidden" id="topupMethod" value="Bank transfer"></div>\n<div class="field"><label>Reference / sender name (optional)</label><input id="topupReference" maxlength="120" placeholder="Reference number or sender name"></div>\n<div class="field"><label>Payment screenshot</label><label class="drop" id="dropZone"><input id="topupProof" type="file" accept="image/*"><img id="dropPreview" alt="Screenshot preview"><span class="drop-t"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg><b>Tap to upload screenshot</b><small>JPG or PNG, up to 5 MB</small></span><small id="dropName"></small></label></div>\n<button class="btn primary wide" onclick="submitTopup()">Send top-up request</button>\n<p class="muted center" style="margin:12px 0 0">Your wallet is credited after the admin checks your payment and approves it.</p>\n</div>\n<div class="panel"><h2>My top-up requests</h2><div id="myTopupRows"></div></div>\n</div>\n<div class="admin-only">\n<div class="panel" id="topupAdminPanel">\n<div class="sec-head"><h2>Top-up requests<span class="count-dot" id="topupPendingDot" style="display:none">0</span></h2><div class="range" id="topupFilter"><button type="button" class="chip on" data-f="pending">Pending</button><button type="button" class="chip" data-f="all">All</button></div></div>\n<div class="muted" style="margin-bottom:6px">Check the screenshot before approving.</div>\n<div id="topupAdminRows"></div>\n</div>\n</div>\n</section>\n\n\n<section class="page" id="support">\n<div class="panel reseller-only">\n<h2>Contact support</h2><div class="muted" id="supportContact"></div>\n<div class="field"><label>Subject</label><input id="ticketSubject" maxlength="100" placeholder="What do you need help with?"></div>\n<div class="field"><label>Category</label><select id="ticketCategory"><option>Payment / Wallet</option><option>Key generation</option><option>Product / Price</option><option>Login issue</option><option>Other</option></select></div>\n<div class="field"><label>Message</label><textarea id="ticketMessage" maxlength="3000" placeholder="Describe the issue"></textarea></div>\n<button class="btn primary" onclick="createTicket()">Send to admin</button>\n</div>\n<div class="panel"><h2 id="supportListTitle">Support messages</h2><div id="supportTicketRows"></div></div>\n</section>\n\n<section class="page" id="analytics">\n<div class="sec-head" style="margin-bottom:12px"><h2 style="font-size:19px">Analytics</h2><div class="range" id="anRange"><button type="button" class="chip" data-days="1">Today</button><button type="button" class="chip" data-days="7">7 days</button><button type="button" class="chip on" data-days="30">30 days</button><button type="button" class="chip" data-days="90">90 days</button></div></div>\n<div id="anBody"><div class="empty">Loading…</div></div>\n</section>\n\n<section class="page" id="discord">\n<div class="panel">\n<h2>Discord alerts</h2>\n<p class="muted" style="margin:0 0 16px">Paste two Discord webhook links. The dashboard posts to them automatically, using Sri Lanka time. Keys are never sent.</p>\n<div class="hook-row"><div class="field" style="margin-bottom:0"><label>1 · Payments &amp; orders link</label><input id="hookOrders" type="url" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></div>\n<div class="hint">Key purchases (user, product, price), top-up requests, approvals, balance changes, support tickets, maintenance.</div>\n<button class="btn" type="button" onclick="testDiscord(\'orders\')">Send test</button></div>\n<div class="hook-row"><div class="field" style="margin-bottom:0"><label>2 · Online activity link</label><input id="hookOnline" type="url" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></div>\n<div class="hint">Who logs in, who comes back online, logouts and failed login attempts.</div>\n<button class="btn" type="button" onclick="testDiscord(\'online\')">Send test</button></div>\n<button class="btn primary wide" type="button" onclick="saveDiscord()">Save links</button>\n<div class="muted" id="discordMsg" style="margin-top:10px"></div>\n</div>\n</section>\n\n<section class="page" id="downloads">\n<div class="panel admin-only">\n<h2>Add download</h2>\n<div class="field"><label>Product name</label><input id="downloadProduct" maxlength="80" placeholder="Product"></div>\n<div class="field"><label>Download title</label><input id="downloadTitle" maxlength="120" placeholder="File or link name"></div>\n<div class="field"><label>External link (optional)</label><input id="downloadUrl" type="url" placeholder="https://..."></div>\n<div class="field"><label>Upload file (optional, max 8 MB)</label><input id="downloadFile" type="file"></div>\n<div class="muted">Add an external link or upload a file. At least one is required.</div>\n<button class="btn primary wide" onclick="addDownload()">Save download</button>\n</div>\n<div class="panel"><h2>Available downloads</h2><div id="downloadRows"></div></div>\n</section>\n\n<footer>SHADOWXCHEATZZ • RESELLER DASHBOARD</footer>\n</div></div>\n<div class="maint" id="maintScreen"><div class="big">🛠️</div><h1>Under Maintenance</h1><p>The site is being updated. Please wait. This screen will close by itself when maintenance is over.</p><button class="btn" onclick="logout()">Logout</button></div>\n<div class="toast" id="toast"></div>\n\n<script>\nconst $=id=>document.getElementById(id);\nconst SESSION_KEY=\'ffg_session\';\nlet token=\'\', S=null, current=null, txFilter=\'\', purchased=[], expiryTimer=null;\nlet genProd=\'\', genDur=\'\', generating=false, purchasedInfo={product:\'\',duration:\'\'};\nconst RATE=350;\nlet CUR=(()=>{try{return localStorage.getItem(\'ffg_cur\')===\'USD\'?\'USD\':\'LKR\'}catch(e){return \'LKR\'}})();\nconst rnd2=n=>Math.round(Number(n||0)*100)/100;\nconst toDisp=usd=>CUR===\'LKR\'?Number(usd||0)*RATE:Number(usd||0);\nconst fromDisp=v=>{const n=Number(v);if(!isFinite(n))return 0;return Math.round((CUR===\'LKR\'?n/RATE:n)*1e6)/1e6};\nconst dispNum=usd=>String(rnd2(toDisp(usd)));\nfunction money(n){\n  const v=rnd2(toDisp(n));\n  if(CUR===\'LKR\')return \'Rs \'+v.toLocaleString(\'en-US\',{minimumFractionDigits:Number.isInteger(v)?0:2,maximumFractionDigits:2});\n  return \'$\'+v.toFixed(2);\n}\nconst fmtTime=t=>{try{return new Date(t).toLocaleString()}catch(e){return t}};\nconst UNIT_LABELS={Hour:\'Hour(s)\',Day:\'Day(s)\',Month:\'Month(s)\',Year:\'Year(s)\',Lifetime:\'Lifetime\'};\nconst TYPE_LABELS={purchase:\'Key purchase\',topup:\'Balance added\',deduct:\'Balance removed\'};\nfunction safe(s){return String(s??\'\').replace(/[&<>"\']/g,c=>({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[c]))}\nfunction toast(s){const t=$(\'toast\');t.textContent=s;t.classList.add(\'show\');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove(\'show\'),2600)}\nasync function api(path,body,method){\n  const opts={method:method||(body!==undefined?\'POST\':\'GET\'),headers:{\'Content-Type\':\'application/json\',\'X-Token\':token}};\n  if(body!==undefined)opts.body=JSON.stringify(body);\n  let r;try{r=await fetch(path,opts)}catch(e){return {ok:false,status:0,data:{error:\'Network error. Try again.\'}}}\n  let data={};try{data=await r.json()}catch(e){}\n  return {ok:r.ok,status:r.status,data};\n}\nasync function apiForm(path,form,method=\'POST\'){\n  let r;try{r=await fetch(path,{method,headers:{\'X-Token\':token},body:form})}catch(e){return {ok:false,status:0,data:{error:\'Network error. Try again.\'}}}\n  let data={};try{data=await r.json()}catch(e){}\n  return {ok:r.ok,status:r.status,data};\n}\nfunction copyTextValue(value){\n  const done=()=>toast(\'Copied to clipboard.\');\n  if(navigator.clipboard&&window.isSecureContext)return navigator.clipboard.writeText(value).then(done).catch(()=>manualCopy(value));\n  manualCopy(value);\n}\nfunction manualCopy(value){\n  try{const a=document.createElement(\'textarea\');a.value=value;a.style.position=\'fixed\';a.style.opacity=\'0\';document.body.appendChild(a);a.select();const ok=document.execCommand(\'copy\');a.remove();toast(ok?\'Copied to clipboard.\':\'Copy unavailable. Select and copy manually.\')}\n  catch(e){toast(\'Copy unavailable. Select and copy manually.\')}\n}\n\n/* session: stays logged in for 2 hours */\nfunction saveSession(t,role,name,seconds){\n  localStorage.setItem(SESSION_KEY,JSON.stringify({token:t,role,name,expires:Date.now()+seconds*1000}));\n}\nfunction loadSession(){\n  try{const s=JSON.parse(localStorage.getItem(SESSION_KEY)||\'null\');if(!s||Date.now()>s.expires){localStorage.removeItem(SESSION_KEY);return null}return s}catch(e){return null}\n}\nfunction clearSession(){localStorage.removeItem(SESSION_KEY);clearTimeout(expiryTimer)}\nfunction armExpiry(expires){\n  clearTimeout(expiryTimer);\n  expiryTimer=setTimeout(()=>{toast(\'Your session ended. Please sign in again.\');logout()},Math.max(0,expires-Date.now()));\n}\nfunction showLogin(){\n  $(\'maintScreen\').classList.remove(\'show\');\n  $(\'app\').style.display=\'none\';$(\'app\').classList.remove(\'entering\');\n  const ls=$(\'loginScreen\');ls.classList.remove(\'leaving\');ls.style.display=\'grid\';\n}\nfunction enterApp(animate){if(animate)welcomeSplash(current&&current.name);\n  const ls=$(\'loginScreen\');\n  const show=()=>{\n    ls.style.display=\'none\';ls.classList.remove(\'leaving\');\n    const app=$(\'app\');app.style.display=\'block\';\n    if(animate){app.classList.add(\'entering\');setTimeout(()=>app.classList.remove(\'entering\'),600)}\n    document.querySelectorAll(\'.admin-only\').forEach(x=>x.style.display=current.role===\'admin\'?\'\':\'none\');\n    document.querySelectorAll(\'.reseller-only\').forEach(x=>x.style.display=current.role===\'reseller\'?\'\':\'none\');\n    $(\'myKeysSettingsBtn\').style.display=\'\';\n    showPage(\'generator\');\n  };\n  if(animate&&ls.style.display!==\'none\'){ls.classList.add(\'leaving\');setTimeout(show,340)}else show();\n}\nasync function logout(){\n  if(token)await api(\'/api/logout\',{});\n  token=\'\';current=null;S=null;purchased=[];txFilter=\'\';\n  clearSession();$(\'myKeysMenu\').classList.remove(\'open\');\n  showLogin();\n}\nfunction toggleSettingsMenu(force){\n  const menu=$(\'settingsMenu\'),backdrop=$(\'settingsBackdrop\');\n  const open=typeof force===\'boolean\'?force:!menu.classList.contains(\'open\');\n  menu.classList.toggle(\'open\',open);backdrop.classList.toggle(\'open\',open);\n  document.body.style.overflow=open?\'hidden\':\'\';\n}\ndocument.addEventListener(\'keydown\',e=>{if(e.key===\'Escape\')toggleSettingsMenu(false)});\nfunction showPage(id){\n  document.querySelectorAll(\'#nav button[data-page]\').forEach(b=>b.classList.toggle(\'active\',b.dataset.page===id));\n  document.querySelectorAll(\'#settingsMenu button[data-page]\').forEach(b=>b.classList.toggle(\'active\',b.dataset.page===id));\n  document.querySelectorAll(\'.page\').forEach(p=>p.classList.toggle(\'active\',p.id===id));\n  toggleSettingsMenu(false);\n  if(id===\'transactions\'&&!txFilter)renderTx();\n  if(id===\'topup\')renderTopups();if(id===\'vps\')renderVps();\n  if(id===\'support\')renderSupport();\n  if(id===\'downloads\')renderDownloads();\n  if(id===\'analytics\')loadAnalytics();\n  if(id===\'discord\')renderDiscord();\n}\ndocument.querySelectorAll(\'#nav button[data-page],#settingsMenu button[data-page]\').forEach(b=>b.addEventListener(\'click\',()=>showPage(b.dataset.page)));\n\n$(\'loginForm\').addEventListener(\'submit\',async e=>{\n  e.preventDefault();\n  const button=$(\'loginSubmit\'),loader=$(\'loginLoading\');\n  button.disabled=true;button.textContent=\'SIGNING IN...\';loader.classList.add(\'show\');\n  try{\n    const r=await api(\'/api/login\',{name:$(\'loginName\').value.trim(),pass:$(\'loginPass\').value});\n    if(!r.ok){toast(r.data.error||\'Incorrect username or password.\');return;}\n    token=r.data.token;current={role:r.data.role,name:r.data.name};\n    saveSession(token,current.role,current.name,r.data.expiresIn||7200);\n    armExpiry(Date.now()+(r.data.expiresIn||7200)*1000);\n    $(\'loginPass\').value=\'\';\n    if(await refresh(false))enterApp(true);\n    else toast(\'Could not open the dashboard. Please try again.\');\n  }catch(err){console.error(err);toast(\'Could not sign in. Please try again.\')}\n  finally{if($(\'loginScreen\').style.display!==\'none\'){button.disabled=false;button.textContent=\'SIGN IN →\';loader.classList.remove(\'show\')}}\n});\n$(\'loginPass\').addEventListener(\'keydown\',e=>{});\n\nasync function refresh(silent){\n  const r=await api(\'/api/state\');\n  if(r.status===401){if(!silent)toast(\'Your session ended. Please sign in again.\');if(!silent||!token)return false;clearSession();showLogin();return false}\n  if(!r.ok){if(!silent)toast(r.data.error||\'Could not load data.\');return false}\n  S=r.data;current={role:S.role,name:S.name};\n  try{render()}catch(err){console.error(\'render\',err)}\n  return true;\n}\n\n/* product + price helpers */\nfunction priceFor(prices,product,duration){\n  const v=(prices||{})[product+\'|\'+duration];\n  if(v!==undefined)return Number(v);\n  const p=(S&&S.productPrices||[]).find(x=>x.product===product&&x.duration===duration);\n  return p?Number(p.price):null;\n}\nconst fmtPrice=v=>v===null||v===undefined?\'Not set\':money(v);\nfunction subsFor(product,prices){\n  const set=new Set((S.productSubs||{})[product]||[]);\n  Object.keys(prices||{}).forEach(k=>{if(k.startsWith(product+\'|\'))set.add(k.slice(product.length+1))});\n  return S.durations.filter(d=>set.has(d));\n}\nfunction fillDur(id,labels){\n  const el=$(id),v=el.value;\n  el.innerHTML=labels.length?labels.map(d=>\'<option value="\'+safe(d)+\'">\'+safe(d)+\'</option>\').join(\'\'):\'<option value="">No subscription</option>\';\n  if(labels.includes(v))el.value=v;\n}\nfunction refreshDurSelects(){\n  fillDur(\'stockDuration\',subsFor($(\'stockProduct\').value,null));\n  fillDur(\'priceDurationAdmin\',subsFor($(\'priceProduct\').value,null));\n}\nfunction fillSelects(){\n  const prodOpts=S.products.map(p=>\'<option value="\'+safe(p)+\'">\'+safe(p)+\'</option>\').join(\'\');\n  [\'stockProduct\',\'priceProduct\'].forEach(id=>{const el=$(id),v=el.value;el.innerHTML=prodOpts;if(S.products.includes(v))el.value=v});\n  refreshDurSelects();\n  syncCombos();\n  const un=$(\'newDurUnit\'),uv=un.value;\n  un.innerHTML=(S.units||[]).map(u=>\'<option value="\'+u+\'">\'+UNIT_LABELS[u]+\'</option>\').join(\'\');\n  un.value=uv||\'Day\';\n}\nfunction updatePrice(){\n  if(!S||generating)return;\n  const btn=$(\'genBtn\');\n  const price=(genProd&&genDur)?priceFor(S.prices,genProd,genDur):null;\n  const qty=Math.max(1,Math.min(20,Number($(\'quantity\').value)||1));\n  if(price===null){$(\'totalSmall\').textContent=\'—\';btn.disabled=true;return}\n  btn.disabled=false;\n  $(\'totalSmall\').textContent=money(price*qty);\n}\n/* searchable boxes: tap, search, pick */\nfunction makeCombo(boxId,listId,getOpts,onPick){\n  const box=$(boxId),list=$(listId);let timer;\n  const draw=f=>{\n    const q=(f||\'\').trim().toLowerCase(),all=getOpts();\n    const m=all.filter(o=>o.toLowerCase().includes(q));\n    list.innerHTML=m.length?m.map(o=>\'<div class="combo-item" data-v="\'+safe(o)+\'">\'+safe(o)+\'</div>\').join(\'\'):\'<div class="combo-empty">\'+(all.length?\'No match\':\'Nothing available\')+\'</div>\';\n  };\n  const open=()=>{if(box.disabled)return;draw(\'\');list.classList.add(\'open\')};\n  const close=()=>list.classList.remove(\'open\');\n  box.addEventListener(\'focus\',()=>{clearTimeout(timer);box.select();open()});\n  box.addEventListener(\'click\',()=>{if(!list.classList.contains(\'open\'))open()});\n  box.addEventListener(\'input\',()=>{draw(box.value);list.classList.add(\'open\')});\n  let touching=false;list.addEventListener(\'touchstart\',()=>{touching=true;clearTimeout(timer)},{passive:true});list.addEventListener(\'touchend\',()=>{touching=false;timer=setTimeout(()=>{if(document.activeElement!==box){close();box.value=box._v||\'\'}},350)},{passive:true});box.addEventListener(\'blur\',()=>{timer=setTimeout(()=>{if(touching)return;close();box.value=box._v||\'\'},200)});\n  list.addEventListener(\'mousedown\',e=>e.preventDefault());\n  list.addEventListener(\'click\',e=>{\n    const it=e.target.closest(\'.combo-item\');if(!it)return;\n    box._v=it.dataset.v;box.value=it.dataset.v;close();box.blur();onPick(it.dataset.v);\n  });\n  return {set(v){if(document.activeElement===box)return;box._v=v||\'\';box.value=v||\'\'}};\n}\nconst prodCombo=makeCombo(\'productBox\',\'productList\',()=>S?S.products:[],v=>{genProd=v;genDur=\'\';syncCombos();updatePrice()});\nconst durCombo=makeCombo(\'durationBox\',\'durationList\',()=>(S&&genProd)?subsFor(genProd,S.prices):[],v=>{genDur=v;updatePrice()});\nfunction syncCombos(){\n  if(!S)return;\n  if(genProd&&!S.products.includes(genProd))genProd=\'\';\n  if(genDur&&!subsFor(genProd,S.prices).includes(genDur))genDur=\'\';\n  prodCombo.set(genProd);durCombo.set(genDur);\n  $(\'durationBox\').disabled=!genProd;\n  $(\'durationBox\').placeholder=genProd?\'Select subscription\':\'Select product first\';\n}\n$(\'quantity\').addEventListener(\'input\',updatePrice);\n$(\'quantity\').addEventListener(\'change\',updatePrice);\n$(\'stockProduct\').addEventListener(\'change\',refreshDurSelects);\n$(\'priceProduct\').addEventListener(\'change\',refreshDurSelects);\n\nasync function assignKeys(){\n  if(generating)return;\n  if(!genProd||!genDur)return toast(\'Select product and subscription first.\');\n  const qty=Math.max(1,Math.min(20,Number($(\'quantity\').value)||1));\n  const product=genProd,duration=genDur,btn=$(\'genBtn\');\n  generating=true;btn.disabled=true;$(\'genMsg\').style.display=\'none\';\n  for(let s=5;s>0;s--){btn.textContent=\'Generating... \'+s+\'s\';await new Promise(r=>setTimeout(r,1000))}\n  const r=await api(\'/api/assign\',{product,duration,qty});\n  generating=false;btn.textContent=\'Generate Keys\';\n  if(!r.ok){toast(r.data.required!==undefined?\'Insufficient balance. Required: \'+money(r.data.required):(r.data.error||\'Could not generate keys.\'));await refresh(false);updatePrice();return}\n  purchased=r.data.keys;purchasedInfo={product,duration};\n  $(\'genMsg\').style.display=\'block\';\n  $(\'genMsg\').textContent=purchased.length+\' key(s) generated. Paid \'+money(r.data.total)+\'. Balance: \'+money(r.data.balance)+\'.\';\n  toast(purchased.length+\' key(s) generated.\');\n  await refresh(false);\n  renderPurchased();\n}\nfunction renderPurchased(){\n  const panel=$(\'purchasedPanel\');\n  if(!purchased.length){panel.classList.add(\'hidden\');return}\n  panel.classList.remove(\'hidden\');\n  const product=purchasedInfo.product,duration=purchasedInfo.duration;\n  $(\'purchasedList\').innerHTML=purchased.map((k,i)=>\'<div class="keyrow"><div><div class="pn">\'+safe(product)+\' · \'+safe(duration)+\'</div><div class="mono">\'+safe(k)+\'</div></div><button class="btn" data-pcopy="\'+i+\'">Copy</button></div>\').join(\'\');\n}\n$(\'purchasedList\').addEventListener(\'click\',e=>{const i=e.target.dataset.pcopy;if(i!==undefined)copyTextValue(purchased[+i])});\nfunction copyPurchased(){if(!purchased.length)return toast(\'No keys yet.\');copyTextValue(purchased.join(\'\\n\'))}\n\n/* my keys */\nfunction toggleMyKeysMenu(force){\n  const menu=$(\'myKeysMenu\');\n  const open=typeof force===\'boolean\'?force:!menu.classList.contains(\'open\');\n  if(open)renderMyKeysDropdown();\n  menu.classList.toggle(\'open\',open);\n}\nfunction renderMyKeysDropdown(){\n  const list=$(\'myKeysDropdownList\'),keys=(S&&S.myKeys)||[];\n  if(!keys.length){list.innerHTML=\'<div class="mykeys-empty">You have not bought any keys yet.</div>\';return}\n  list.innerHTML=keys.map((x,i)=>\'<div class="keyrow"><div><div class="pn">\'+safe(x.product)+\' · \'+safe(x.duration)+\'</div><div class="mono">\'+safe(x.key)+\'</div></div><button class="btn" data-mcopy="\'+i+\'">Copy</button></div>\').join(\'\');\n}\n$(\'myKeysDropdownList\').addEventListener(\'click\',e=>{const i=e.target.dataset.mcopy;if(i!==undefined)copyTextValue(S.myKeys[+i].key)});\nfunction copyAllMyKeys(){const keys=(S&&S.myKeys)||[];if(!keys.length)return toast(\'No keys yet.\');copyTextValue(keys.map(x=>x.key).join(\'\\n\'))}\n\nfunction renderKeysPage(){\n  const isAdmin=S.role===\'admin\';\n  const rows=isAdmin?S.allKeys:S.myKeys;\n  $(\'keysTitle\').textContent=isAdmin?\'All sold keys\':\'My Keys\';\n  $(\'myKeys\').innerHTML=rows.length\n    ?rows.map((x,i)=>\'<tr><td>\'+safe(x.product)+\'</td><td>\'+safe(x.duration)+\'</td><td class="mono">\'+safe(x.key)+\'</td><td>\'+safe(x.owner||\'-\')+\'</td><td>\'+safe(x.date||\'\')+\'</td><td><button class="btn" data-kcopy="\'+i+\'">Copy</button></td></tr>\').join(\'\')\n    :\'<tr><td colspan="6" class="empty">No keys yet.</td></tr>\';\n  $(\'myKeys\').dataset.src=isAdmin?\'all\':\'mine\';\n}\n$(\'myKeys\').addEventListener(\'click\',e=>{const i=e.target.dataset.kcopy;if(i===undefined)return;const rows=$(\'myKeys\').dataset.src===\'all\'?S.allKeys:S.myKeys;copyTextValue(rows[+i].key)});\nfunction copyAllKeysPage(){const rows=$(\'myKeys\').dataset.src===\'all\'?S.allKeys:S.myKeys;if(!rows.length)return toast(\'No keys yet.\');copyTextValue(rows.map(x=>x.key).join(\'\\n\'))}\n\n/* transactions (admin) */\nfunction filterTx(name){txFilter=name||\'\';renderTx();if(name)showPage(\'transactions\')}\nfunction renderTx(){\n  if(!S||S.role!==\'admin\')return;\n  const all=S.transactions||[];\n  const rows=txFilter?all.filter(t=>t.user===txFilter):all;\n  $(\'txTitle\').textContent=txFilter?\'Transactions of \'+txFilter:\'All transactions\';\n  if(txFilter){\n    const added=rows.filter(t=>t.kind===\'topup\').reduce((a,t)=>a+t.amount,0);\n    const removed=rows.filter(t=>t.kind===\'deduct\').reduce((a,t)=>a-t.amount,0);\n    const spent=rows.filter(t=>t.kind===\'purchase\').reduce((a,t)=>a-t.amount,0);\n    const acc=(S.resellers||[]).find(x=>x.name===txFilter);\n    const bal=acc?acc.balance:(txFilter===S.name?S.balance:0);\n    $(\'txSummary\').textContent=\'Current balance \'+money(bal)+\' · Added \'+money(added)+\' · Removed \'+money(removed)+\' · Spent \'+money(spent);\n  }else $(\'txSummary\').textContent=all.length+\' transaction(s)\';\n  $(\'txRows\').innerHTML=rows.length?rows.map(t=>{\n    const what=t.kind===\'purchase\'?safe(t.product)+(t.qty?\' × \'+t.qty:\'\'):safe(t.note||\'\');\n    const cls=t.amount<0?\'neg\':\'pos\';\n    return \'<tr><td>\'+safe(fmtTime(t.time))+\'</td><td><span class="link" data-txuser="\'+safe(t.user)+\'">\'+safe(t.user)+\'</span></td>\'+\n      \'<td>\'+safe(TYPE_LABELS[t.kind]||t.kind)+\'</td><td>\'+what+\'</td><td>\'+safe(t.duration||\'\')+\'</td><td>\'+(t.qty||\'\')+\'</td>\'+\n      \'<td class="\'+cls+\'">\'+(t.amount<0?\'−\':\'+\')+money(Math.abs(t.amount))+\'</td><td>\'+safe(t.by)+\'</td><td>\'+money(t.balance)+\'</td></tr>\';\n  }).join(\'\'):\'<tr><td colspan="9" class="empty">No transactions.</td></tr>\';\n}\n$(\'txRows\').addEventListener(\'click\',e=>{const u=e.target.dataset.txuser;if(u)filterTx(u)});\nfunction renderMyTx(){}\n\n/* stock (admin) */\nasync function addStock(){\n  const keys=$(\'stockInput\').value.split(/\\r?\\n/).map(x=>x.trim()).filter(Boolean);\n  const r=await api(\'/api/stock\',{product:$(\'stockProduct\').value,duration:$(\'stockDuration\').value,keys});\n  if(!r.ok)return toast(r.data.error||\'Could not add keys.\');\n  $(\'stockInput\').value=\'\';toast(r.data.added+\' key(s) added.\');await refresh(false);\n}\nfunction renderStock(){\n  $(\'totalStock\').textContent=S.inventoryTotal+S.assignedTotal;\n  $(\'assignedStock\').textContent=S.assignedTotal;\n  $(\'availableStock\').textContent=S.inventoryTotal;\n  $(\'stockRows\').innerHTML=S.inventory.length\n    ?S.inventory.map(g=>\'<tr><td>\'+safe(g.product)+\'</td><td>\'+safe(g.duration)+\'</td><td>\'+g.count+\'</td></tr>\').join(\'\')\n    :\'<tr><td colspan="3" class="empty">No stock yet.</td></tr>\';\n}\n\n/* accounts + balances (admin) */\nasync function createReseller(){\n  const name=$(\'newResellerName\').value.trim();\n  const r=await api(\'/api/resellers\',{name,pass:$(\'newResellerPass\').value,coins:fromDisp($(\'newResellerCoins\').value)});\n  if(!r.ok)return toast(r.data.error||\'Could not create login.\');\n  $(\'newResellerName\').value=\'\';$(\'newResellerPass\').value=\'\';$(\'newResellerCoins\').value=\'0\';\n  toast(\'Login created: \'+name);await refresh(false);\n}\nasync function changeCoins(mode){\n  const r=await api(\'/api/coins\',{reseller:$(\'coinReseller\').value,amount:fromDisp($(\'coinAmount\').value),mode,note:$(\'coinNote\').value});\n  if(!r.ok)return toast(r.data.error||\'Could not update balance.\');\n  $(\'coinAmount\').value=\'\';$(\'coinNote\').value=\'\';toast(\'Balance updated.\');await refresh(false);\n}\nfunction deleteResellerByIndex(i){const x=S.resellers[i];if(x)deleteReseller(x.name)}\nasync function deleteReseller(name){\n  if(!confirm(\'Delete reseller \'+name+\'?\'))return;\n  const r=await api(\'/api/resellers/\'+encodeURIComponent(name),undefined,\'DELETE\');\n  if(!r.ok)return toast(r.data.error||\'Could not delete.\');\n  toast(\'Reseller deleted.\');await refresh(false);\n}\n$(\'resellerRows\').addEventListener(\'click\',e=>{\n  const u=e.target.dataset.rname;if(u)return openReseller(u);\n  const i=e.target.dataset.del;if(i!==undefined)deleteResellerByIndex(+i);\n});\nfunction renderAccounts(){\n  $(\'resellerCount\').textContent=S.resellers.length;\n  $(\'resellerCoins\').textContent=money(S.resellers.reduce((a,x)=>a+(Number(x.balance)||0),0));\n  $(\'adminStockCount\').textContent=S.inventoryTotal;\n  $(\'resellerRows\').innerHTML=S.resellers.length\n    ?S.resellers.map((x,i)=>\'<tr><td><span class="link" data-rname="\'+safe(x.name)+\'">\'+safe(x.name)+\'</span></td><td>\'+money(x.balance)+\'</td><td><button class="btn danger" data-del="\'+i+\'">Delete</button></td></tr>\').join(\'\')\n    :\'<tr><td colspan="3" class="empty">No reseller logins yet.</td></tr>\';\n  const accounts=[S.name].concat(S.resellers.map(x=>x.name));\n  const opts=accounts.map(n=>\'<option value="\'+safe(n)+\'">\'+safe(n)+(n===S.name?\' (admin)\':\'\')+\'</option>\').join(\'\');\n  const old=$(\'coinReseller\').value;$(\'coinReseller\').innerHTML=opts;if(accounts.includes(old))$(\'coinReseller\').value=old;\n  const oldP=$(\'priceReseller\').value;\n  $(\'priceReseller\').innerHTML=S.resellers.map(x=>\'<option value="\'+safe(x.name)+\'">\'+safe(x.name)+\'</option>\').join(\'\');\n  if(S.resellers.some(x=>x.name===oldP))$(\'priceReseller\').value=oldP;\n  renderPriceList();\n  renderResellerDetail();\n}\nlet selectedReseller=\'\';\nfunction openReseller(name){selectedReseller=name;renderResellerDetail();$(\'resellerDetail\').scrollIntoView({behavior:\'smooth\',block:\'start\'})}\nfunction closeReseller(){selectedReseller=\'\';renderResellerDetail()}\nlet detailKeys=[];\nfunction renderResellerDetail(){\n  const box=$(\'resellerDetail\');\n  const r=(S.resellers||[]).find(x=>x.name===selectedReseller);\n  if(!r){box.classList.add(\'hidden\');box.innerHTML=\'\';return}\n  detailKeys=S.allKeys.filter(k=>k.owner===r.name);\n  const txs=S.transactions.filter(t=>t.user===r.name);\n  const custom=Object.keys(r.prices||{});\n  box.classList.remove(\'hidden\');\n  box.innerHTML=\'<div class="mykeys-head"><h2 style="margin:0">Account: \'+safe(r.name)+\'</h2><button class="btn" data-rclose="1">Close</button></div>\'+\n    \'<div class="stats" style="margin-top:12px">\'+\n    \'<div class="stat"><small>Username</small><strong style="font-size:15px">\'+safe(r.name)+\'</strong></div>\'+\n    \'<div class="stat"><small>Password</small><strong class="mono" style="font-size:15px">\'+safe(r.password||\'—\')+\'</strong></div>\'+\n    \'<div class="stat"><small>Wallet</small><strong>\'+money(r.balance)+\'</strong></div>\'+\n    \'<div class="stat"><small>Keys bought</small><strong>\'+detailKeys.length+\'</strong></div></div>\'+\n    \'<h2>Keys bought</h2><div class="tablewrap"><table><thead><tr><th>Product</th><th>Duration</th><th>Key</th><th>Date</th><th></th></tr></thead><tbody>\'+\n    (detailKeys.length?detailKeys.map((k,i)=>\'<tr><td>\'+safe(k.product)+\'</td><td>\'+safe(k.duration)+\'</td><td class="mono">\'+safe(k.key)+\'</td><td>\'+safe(k.date||\'\')+\'</td><td><button class="btn" data-rkey="\'+i+\'">Copy</button></td></tr>\').join(\'\'):\'<tr><td colspan="5" class="empty">No keys bought yet.</td></tr>\')+\n    \'</tbody></table></div>\'+\n    \'<h2 style="margin-top:14px">Transactions</h2><div class="tablewrap"><table><thead><tr><th>Time</th><th>Type</th><th>Product</th><th>Duration</th><th>Qty</th><th>Amount</th><th>By</th><th>Balance</th></tr></thead><tbody>\'+\n    (txs.length?txs.map(t=>\'<tr><td>\'+safe(fmtTime(t.time))+\'</td><td>\'+safe(TYPE_LABELS[t.kind]||t.kind)+\'</td><td>\'+safe(t.product||(t.note||\'\'))+\'</td><td>\'+safe(t.duration||\'\')+\'</td><td>\'+(t.qty||\'\')+\'</td><td class="\'+(t.amount<0?\'neg\':\'pos\')+\'">\'+(t.amount<0?\'−\':\'+\')+money(Math.abs(t.amount))+\'</td><td>\'+safe(t.by)+\'</td><td>\'+money(t.balance)+\'</td></tr>\').join(\'\'):\'<tr><td colspan="8" class="empty">No transactions yet.</td></tr>\')+\n    \'</tbody></table></div>\'+\n    \'<h2 style="margin-top:14px">Custom prices</h2><div class="notice">\'+(custom.length?custom.map(k=>{const [p,d]=k.split(\'|\');return safe(p)+\' · \'+safe(d)+\': \'+money(r.prices[k])}).join(\'<br>\'):\'None. Product prices apply.\')+\'</div>\';\n}\n$(\'resellerDetail\').addEventListener(\'click\',e=>{\n  if(e.target.dataset.rclose){return closeReseller()}\n  const i=e.target.dataset.rkey;if(i!==undefined)copyTextValue(detailKeys[+i].key);\n});\nfunction renderPriceList(){\n  const r=(S.resellers||[]).find(x=>x.name===$(\'priceReseller\').value),el=$(\'priceList\');\n  if(!r){el.textContent=\'Select a reseller to see their prices.\';return}\n  el.innerHTML=\'<b>\'+safe(r.name)+\'</b><br>\'+S.products.map(p=>{\n    const subs=subsFor(p,r.prices);\n    return \'<div style="margin-top:8px"><b>\'+safe(p)+\'</b><br>\'+(subs.length?subs.map(d=>safe(d)+\': \'+fmtPrice(priceFor(r.prices,p,d))+(r.prices[p+\'|\'+d]!==undefined?\' (custom)\':\'\')).join(\' · \'):\'No subscriptions\')+\'</div>\';\n  }).join(\'\');\n}\n$(\'priceReseller\').addEventListener(\'change\',renderPriceList);\nasync function saveIndividualPrice(){\n  const reseller=$(\'priceReseller\').value;\n  if($(\'priceAmount\').value===\'\')return toast(\'Enter a price.\');\n  const amount=fromDisp($(\'priceAmount\').value);\n  const r=await api(\'/api/prices\',{reseller,product:$(\'priceProduct\').value,duration:$(\'priceDurationAdmin\').value,amount});\n  if(!r.ok)return toast(r.data.error||\'Could not save price.\');\n  toast(\'Price saved for \'+reseller);await refresh(false);\n}\nasync function saveAccount(){\n  const r=await api(\'/api/account\',{currentPass:$(\'accCur\').value,newName:$(\'accName\').value.trim(),newPass:$(\'accNew\').value});\n  if(!r.ok)return $(\'accMsg\').textContent=r.data.error||\'Could not save.\';\n  current.name=r.data.name;$(\'accCur\').value=\'\';$(\'accNew\').value=\'\';\n  $(\'accMsg\').textContent=\'Saved.\';toast(\'Account updated.\');await refresh(false);\n}\n\n/* catalog (admin): products and their own subscriptions + prices */\nfunction renderCatalog(){\n  $(\'prodAdminRows\').innerHTML=S.products.map(p=>\'<tr><td><input value="\'+safe(p)+\'" data-pren="\'+safe(p)+\'"></td><td><button class="btn danger" data-pdel="\'+safe(p)+\'">Delete</button></td></tr>\').join(\'\')||\'<tr><td colspan="2" class="empty">No products yet.</td></tr>\';\n  const el=$(\'ppProduct\'),v=el.value;\n  el.innerHTML=S.products.map(x=>\'<option value="\'+safe(x)+\'">\'+safe(x)+\'</option>\').join(\'\');\n  if(S.products.includes(v))el.value=v;\n  renderProductSubs();\n}\nfunction renderProductSubs(){\n  const p=$(\'ppProduct\').value;\n  const rows=(S.productPrices||[]).filter(x=>x.product===p).sort((a,b)=>S.durations.indexOf(a.duration)-S.durations.indexOf(b.duration));\n  $(\'ppRows\').innerHTML=rows.length\n    ?rows.map(x=>\'<tr><td>\'+safe(x.duration)+\'</td><td><input type="number" min="0" step="0.01" value="\'+dispNum(x.price)+\'" data-ppedit="\'+safe(x.duration)+\'" style="width:110px"></td><td><button class="btn danger" data-ppdel="\'+safe(x.duration)+\'">Delete</button></td></tr>\').join(\'\')\n    :\'<tr><td colspan="3" class="empty">No subscriptions for this product yet. Add one above.</td></tr>\';\n}\n$(\'ppProduct\').addEventListener(\'change\',renderProductSubs);\nasync function addProductSub(){\n  const product=$(\'ppProduct\').value;\n  if(!product)return toast(\'Add a product first.\');\n  if($(\'ppPrice\').value===\'\')return toast(\'Enter a price.\');\n  const price=fromDisp($(\'ppPrice\').value);\n  const r=await api(\'/api/product-subs\',{product,amount:$(\'newDurAmt\').value,unit:$(\'newDurUnit\').value,price});\n  if(!r.ok)return toast(r.data.error||\'Could not add subscription.\');\n  $(\'ppPrice\').value=\'\';toast(\'Subscription added to \'+product+\'.\');await refresh(false);\n}\n$(\'ppRows\').addEventListener(\'change\',async e=>{\n  const dur=e.target.dataset.ppedit;if(!dur)return;\n  if(e.target.value===\'\'){toast(\'Enter a price.\');return refresh(false)}\n  const r=await api(\'/api/product-prices\',{product:$(\'ppProduct\').value,duration:dur,price:fromDisp(e.target.value)});\n  toast(r.ok?\'Price saved.\':(r.data.error||\'Could not save price.\'));await refresh(false);\n});\n$(\'ppRows\').addEventListener(\'click\',async e=>{\n  const dur=e.target.dataset.ppdel;if(!dur)return;\n  if(!confirm(\'Delete "\'+dur+\'" from this product?\'))return;\n  const r=await api(\'/api/product-prices\',{product:$(\'ppProduct\').value,duration:dur},\'DELETE\');\n  toast(r.ok?\'Subscription removed.\':(r.data.error||\'Could not remove.\'));await refresh(false);\n});\nasync function addProduct(){\n  const r=await api(\'/api/products\',{name:$(\'newProdName\').value.trim()});\n  if(!r.ok)return toast(r.data.error||\'Could not add product.\');\n  $(\'newProdName\').value=\'\';toast(\'Product added.\');await refresh(false);\n}\n$(\'prodAdminRows\').addEventListener(\'change\',async e=>{\n  const old=e.target.dataset.pren;if(!old)return;\n  const r=await api(\'/api/products/\'+encodeURIComponent(old),{name:e.target.value.trim()},\'PUT\');\n  if(!r.ok)toast(r.data.error||\'Could not rename.\');else toast(\'Product renamed.\');\n  await refresh(false);\n});\n$(\'prodAdminRows\').addEventListener(\'click\',async e=>{\n  const name=e.target.dataset.pdel;if(!name)return;\n  if(!confirm(\'Delete product "\'+name+\'"? Its keys in stock will be removed.\'))return;\n  const r=await api(\'/api/products/\'+encodeURIComponent(name),undefined,\'DELETE\');\n  if(!r.ok)return toast(r.data.error||\'Could not delete.\');\n  toast(\'Product deleted.\');await refresh(false);\n});\n/* maintenance */\nfunction renderMaint(){\n  const on=!!S.maintenance,isAdmin=S.role===\'admin\';\n  $(\'maintScreen\').classList.toggle(\'show\',on&&!isAdmin);\n  $(\'maintSwitch\').classList.toggle(\'on\',on);\n  $(\'maintState\').textContent=on?\'ON\':\'OFF\';\n  if(on&&!isAdmin)toggleMyKeysMenu(false);\n}\nasync function toggleMaintenance(){\n  const r=await api(\'/api/maintenance\',{on:!S.maintenance});\n  if(!r.ok)return toast(r.data.error||\'Could not change maintenance.\');\n  toast(\'Maintenance \'+(r.data.maintenance?\'ON\':\'OFF\'));await refresh(false);\n}\nsetInterval(async()=>{\n  if(!token||!current||!S||document.hidden)return;\n  try{\n    if(current.role!==\'admin\'){\n      const r=await fetch(\'/api/status\');const d=await r.json();\n      if(!!d.maintenance!==!!S.maintenance){await refresh(true);return}\n    }\n    const page=document.querySelector(\'.page.active\');\n    if(page&&(page.id===\'support\'||page.id===\'topup\'))await refresh(true);\n  }catch(e){}\n},10000);\n\n/* render everything for current data */\nfunction render(){\n  if(!S||!current)return;\n  renderMaint();\n  fillSelects();\n  const isAdmin=S.role===\'admin\';\n  $(\'balance\').textContent=money(S.balance);\n  $(\'drawerBalance\').textContent=money(S.balance);\n  $(\'panelTitle\').textContent=isAdmin?\'Admin Panel\':\'Seller Panel\';\n  $(\'drawerName\').textContent=S.name||\'\';\n  $(\'drawerAvatar\').textContent=(S.name||\'?\').replace(/^[^A-Za-z0-9]+/,\'\').charAt(0).toUpperCase()||\'?\';\n  $(\'drawerRole\').textContent=isAdmin?\'ADMIN\':\'RESELLER\';\n  document.querySelectorAll(\'#settingsMenu [data-res]\').forEach(el=>{el.textContent=isAdmin?el.dataset.adm:el.dataset.res});\n  $(\'myKeysSettingsBtn\').style.display=\'\';\n  document.querySelectorAll(\'.admin-only\').forEach(x=>x.style.display=isAdmin?\'\':\'none\');\n  $(\'priceAmount\').placeholder=\'Price\';\n  renderKeysPage();\n  renderMyKeysDropdown();\n  updatePrice();\n  renderPurchased();\n  document.querySelectorAll(\'.reseller-only\').forEach(x=>x.style.display=isAdmin?\'none\':\'\');\n  if(isAdmin||S.role===\'financial\'){renderStock();renderAccounts();renderCatalog();renderTx();renderAdminPortal();renderDiscord()}\n  renderTopups();renderSupport();renderDownloads();applyRoleUI();renderVps();notifyNew();\n}\n\n/* wallet top-ups: see the wallet section below */\n$(\'topupAdminRows\').addEventListener(\'click\',async e=>{\n  const id=e.target.dataset.proof;if(id){openTopupProof(id);return}\n  const approve=e.target.dataset.approve;if(approve){if(!confirm(\'Approve this payment and credit the reseller wallet?\'))return;const r=await api(\'/api/admin/topups/\'+encodeURIComponent(approve)+\'/approve\',{});if(!r.ok)return toast(r.data.error||\'Could not approve.\');toast(\'Payment approved and wallet credited.\');await refresh(false);return}\n  const reject=e.target.dataset.reject;if(reject){const note=prompt(\'Reason for rejection (optional):\')||\'\';const r=await api(\'/api/admin/topups/\'+encodeURIComponent(reject)+\'/reject\',{note});if(!r.ok)return toast(r.data.error||\'Could not reject.\');toast(\'Request rejected.\');await refresh(false)}\n});\nasync function openTopupProof(id){\n  let r;try{r=await fetch(\'/api/admin/topups/\'+encodeURIComponent(id)+\'/proof\',{headers:{\'X-Token\':token}})}catch(e){return toast(\'Could not open proof.\')}\n  if(!r.ok)return toast(\'Could not open proof.\');\n  const blob=await r.blob(),url=URL.createObjectURL(blob),w=window.open(\'\',\'_blank\');\n  if(!w){URL.revokeObjectURL(url);return toast(\'Allow pop-ups to view proof.\')}\n  w.document.write(\'<title>Payment proof</title><meta name="viewport" content="width=device-width,initial-scale=1"><body style="margin:0;background:#10091d;display:grid;place-items:center;min-height:100vh"><img style="max-width:96vw;max-height:96vh;object-fit:contain" src="\'+url+\'"></body>\');\n  w.addEventListener(\'beforeunload\',()=>URL.revokeObjectURL(url));\n}\n\n/* admin account and portal settings */\nasync function createAdmin(){\n  const name=$(\'newAdminName\').value.trim(),pass=$(\'newAdminPass\').value;\n  const r=await api(\'/api/admins\',{name,pass,role:$(\'newAdminRole\').value});\n  if(!r.ok){$(\'adminCreateMsg\').textContent=r.data.error||\'Could not create admin.\';return}\n  $(\'newAdminName\').value=\'\';$(\'newAdminPass\').value=\'\';$(\'adminCreateMsg\').textContent=\'Admin login created.\';toast(\'Admin login created.\');await refresh(false);\n}\nasync function savePortalSettings(){\n  const r=await api(\'/api/admin/settings\',{paymentInstructions:$(\'adminPaymentInstructions\').value,supportEmail:$(\'adminSupportEmail\').value.trim()});\n  if(!r.ok){$(\'portalSettingsMsg\').textContent=r.data.error||\'Could not save settings.\';return}\n  $(\'portalSettingsMsg\').textContent=\'Saved.\';toast(\'Portal settings saved.\');await refresh(false);\n}\nfunction renderAdminPortal(){\n  if(!S||S.role!==\'admin\')return;\n  $(\'adminPaymentInstructions\').value=(S.settings&&S.settings.paymentInstructions)||\'\';\n  $(\'adminSupportEmail\').value=(S.settings&&S.settings.supportEmail)||\'\';\n  const admins=S.admins||[];\n  $(\'adminUsersRows\').innerHTML=admins.length?admins.map(x=>\'<div class="download-item"><div><b>\'+safe(x.name)+\'</b><div class="muted">\'+(x.role===\'financial\'?\'Financial admin\':\'Administrator\')+\'</div></div></div>\').join(\'\'):\'<div class="empty">No admin accounts.</div>\';\n}\n\n/* support tickets */\nasync function createTicket(){\n  const subject=$(\'ticketSubject\').value.trim(),message=$(\'ticketMessage\').value.trim();\n  if(!subject||!message)return toast(\'Enter a subject and message.\');\n  const r=await api(\'/api/support\',{subject,category:$(\'ticketCategory\').value,message});\n  if(!r.ok)return toast(r.data.error||\'Could not send message.\');\n  $(\'ticketSubject\').value=\'\';$(\'ticketMessage\').value=\'\';toast(\'Message sent to admin.\');await refresh(false);\n}\nasync function replyTicket(id){\n  const input=$(\'reply-\'+id),message=input?input.value.trim():\'\';if(!message)return toast(\'Type a reply first.\');\n  const r=await api(\'/api/support/\'+encodeURIComponent(id)+\'/reply\',{message});\n  if(!r.ok)return toast(r.data.error||\'Could not send reply.\');\n  toast(\'Reply sent.\');await refresh(false);\n}\nfunction renderSupport(){\n  if(!S)return;\n  const email=(S.settings&&S.settings.supportEmail)||\'\';\n  $(\'supportContact\').innerHTML=email?\'Support email: <a href="mailto:\'+safe(email)+\'">\'+safe(email)+\'</a>\':\'Use the message form below to contact admin.\';\n  const tickets=S.supportTickets||[];\n  $(\'supportListTitle\').textContent=S.role===\'admin\'?\'Support inbox\':\'My support requests\';\n  $(\'supportTicketRows\').innerHTML=tickets.length?tickets.map(t=>\'<div class="ticket"><div class="mykeys-head"><div><b>\'+safe(t.subject)+\'</b><div class="muted">\'+safe(t.user)+\' · \'+safe(t.category)+\' · \'+safe(t.status.toUpperCase())+\' · \'+safe(t.updated)+\'</div></div></div>\'+(t.messages||[]).map(m=>\'<div class="ticket-message"><small>\'+safe(m.sender)+\' · \'+safe(m.created)+(m.role===\'admin\'?\' · ADMIN\':\'\')+\'</small><div>\'+safe(m.message).replace(/\\n/g,\'<br>\')+\'</div></div>\').join(\'\')+\'<div class="field" style="margin-top:9px"><textarea id="reply-\'+safe(t.id)+\'" rows="2" placeholder="Write a reply"></textarea></div><button class="btn primary" data-ticket-reply="\'+safe(t.id)+\'">Send reply</button></div>\').join(\'\'):\'<div class="empty">No support messages yet.</div>\';\n}\n$(\'supportTicketRows\').addEventListener(\'click\',e=>{const id=e.target.dataset.ticketReply;if(id)replyTicket(id)});\n\n/* downloads */\nasync function addDownload(){\n  const title=$(\'downloadTitle\').value.trim(),url=$(\'downloadUrl\').value.trim(),file=$(\'downloadFile\').files[0];\n  if(!$(\'downloadProduct\').value.trim())return toast(\'Enter the product name.\');\n  if(!title)return toast(\'Enter a download title.\');\n  if(!url&&!file)return toast(\'Add a link or choose a file.\');\n  if(file&&file.size>8*1024*1024)return toast(\'File must be 8 MB or smaller.\');\n  const fd=new FormData();fd.append(\'title\',title);fd.append(\'product\',$(\'downloadProduct\').value.trim());fd.append(\'url\',url);if(file)fd.append(\'file\',file);\n  const r=await apiForm(\'/api/admin/downloads\',fd);\n  if(!r.ok)return toast(r.data.error||\'Could not save download.\');\n  $(\'downloadTitle\').value=\'\';$(\'downloadProduct\').value=\'\';$(\'downloadUrl\').value=\'\';$(\'downloadFile\').value=\'\';toast(\'Download saved.\');await refresh(false);\n}\nfunction renderDownloads(){\n  if(!S)return;const items=S.downloads||[];\n  $(\'downloadRows\').innerHTML=items.length?items.map(x=>\'<div class="download-item"><div><b>\'+safe(x.title)+\'</b><div class="muted">\'+safe(x.product||\'General\')+\' · \'+safe(x.created)+(x.file_name?\' · \'+safe(x.file_name):\'\')+\'</div></div><div class="mykeys-actions">\'+(x.url?\'<a class="btn" href="\'+safe(x.url)+\'" target="_blank" rel="noopener noreferrer">Open link</a>\':\'\')+(x.has_file?\'<button class="btn primary" data-download="\'+safe(x.id)+\'">Download file</button>\':\'\')+(S.role===\'admin\'?\'<button class="btn danger" data-download-delete="\'+safe(x.id)+\'">Delete</button>\':\'\')+\'</div></div>\').join(\'\'):\'<div class="empty">No downloads available.</div>\';\n}\n$(\'downloadRows\').addEventListener(\'click\',async e=>{\n  const id=e.target.dataset.download;if(id){let r;try{r=await fetch(\'/api/downloads/\'+encodeURIComponent(id)+\'/file\',{headers:{\'X-Token\':token}})}catch(err){return toast(\'Download failed.\')};if(!r.ok)return toast(\'Download failed.\');const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement(\'a\');a.href=url;a.download=\'download\';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);return}\n  const del=e.target.dataset.downloadDelete;if(del){if(!confirm(\'Delete this download?\'))return;const r=await api(\'/api/admin/downloads/\'+encodeURIComponent(del),undefined,\'DELETE\');if(!r.ok)return toast(r.data.error||\'Could not delete.\');toast(\'Download deleted.\');await refresh(false)}\n});\n\n/* page-load: restore a session within the last 2 hours */\n(async function start(){\n  const s=loadSession();\n  if(!s){showLogin();return}\n  token=s.token;current={role:s.role,name:s.name};\n  armExpiry(s.expires);\n  if(await refresh(true)){enterApp(false)}else{clearSession();showLogin()}\n})();\n\n/* reseller account: change own password */\nasync function saveMyPassword(){\n  const r=await api(\'/api/password\',{currentPass:$(\'myCurPass\').value,newPass:$(\'myNewPass\').value});\n  if(!r.ok)return $(\'myPassMsg\').textContent=r.data.error||\'Could not change password.\';\n  $(\'myCurPass\').value=\'\';$(\'myNewPass\').value=\'\';$(\'myPassMsg\').textContent=\'Password changed.\';toast(\'Password changed.\');\n}\n\n/* backup + restore (admin) */\nasync function downloadBackup(){\n  const r=await fetch(\'/api/admin/backup\',{headers:{\'X-Token\':token}});\n  if(!r.ok)return toast(\'Could not create backup.\');\n  const blob=await r.blob();\n  const cd=r.headers.get(\'Content-Disposition\')||\'\';\n  const m=cd.match(/filename="([^"]+)"/);\n  const a=document.createElement(\'a\');a.href=URL.createObjectURL(blob);a.download=m?m[1]:\'ShadowX-backup.json\';\n  document.body.appendChild(a);a.click();a.remove();\n  toast(\'Backup downloaded.\');\n}\nasync function restoreBackup(){\n  const f=$(\'restoreFile\').files[0];\n  if(!f)return $(\'restoreMsg\').textContent=\'Choose a backup file first.\';\n  let data;\n  try{data=JSON.parse(await f.text())}catch(e){return $(\'restoreMsg\').textContent=\'This file is not valid.\'}\n  if(!confirm(\'Restore this backup? Accounts, prices, stock and transactions in the file will be added or updated.\'))return;\n  const r=await api(\'/api/admin/restore\',data);\n  if(!r.ok)return $(\'restoreMsg\').textContent=r.data.error||\'Restore failed.\';\n  const c=r.data.counts||{};\n  $(\'restoreMsg\').textContent=\'Restored: \'+Object.keys(c).map(k=>k+\' \'+c[k]).join(\', \')+\'.\';\n  $(\'restoreFile\').value=\'\';toast(\'Backup restored.\');await refresh(false);\n}\n\n\n/* ===== currency (LKR default, switch to USD any time; data stays stored in USD) ===== */\nfunction setCurrency(c){CUR=c===\'USD\'?\'USD\':\'LKR\';try{localStorage.setItem(\'ffg_cur\',CUR)}catch(e){}applyCur()}\nfunction applyCur(){\n  document.querySelectorAll(\'[data-curlabel]\').forEach(el=>{el.textContent=el.dataset.curlabel.replace(\'%c\',CUR===\'LKR\'?\'Rs\':\'$\')});\n  document.querySelectorAll(\'.cur-seg button\').forEach(b=>b.classList.toggle(\'on\',b.dataset.cur===CUR));\n  const hint=CUR===\'LKR\'?\'Prices are entered in LKR (Rs).\':\'Prices are entered in USD ($). Rate: $1 = Rs \'+RATE+\'.\';\n  [\'ppPricePreview\',\'priceAmountPreview\'].forEach(id=>{const e=$(id);if(e)e.textContent=hint});\n  $(\'balance\').textContent=money(S?S.balance:0);$(\'drawerBalance\').textContent=money(S?S.balance:0);\n  if(S){try{render()}catch(err){console.error(\'render\',err)}}\n}\ndocument.querySelectorAll(\'.cur-seg button\').forEach(b=>b.addEventListener(\'click\',()=>setCurrency(b.dataset.cur)));\n\n/* ===== wallet page ===== */\nlet tuFilter=\'pending\';\nfunction copyPayInfo(){const t=$(\'paymentInstructions\').textContent.trim();if(!t)return toast(\'Nothing to copy.\');copyTextValue(t)}\nfunction resetDrop(){$(\'dropZone\').classList.remove(\'has\');$(\'dropPreview\').removeAttribute(\'src\');$(\'dropName\').textContent=\'\';$(\'topupProof\').value=\'\'}\n$(\'topupProof\').addEventListener(\'change\',()=>{\n  const f=$(\'topupProof\').files[0];\n  if(!f){resetDrop();return}\n  $(\'dropName\').textContent=f.name;\n  if(f.type.startsWith(\'image/\')){$(\'dropPreview\').src=URL.createObjectURL(f);$(\'dropZone\').classList.add(\'has\')}\n});\n$(\'quickAmts\').addEventListener(\'click\',e=>{const q=e.target.dataset.q;if(q){$(\'topupAmount\').value=q;$(\'topupAmount\').focus()}});\n$(\'methodChips\').addEventListener(\'click\',e=>{const m=e.target.dataset.m;if(!m)return;$(\'topupMethod\').value=m;document.querySelectorAll(\'#methodChips .chip\').forEach(c=>c.classList.toggle(\'on\',c.dataset.m===m))});\n$(\'topupFilter\').addEventListener(\'click\',e=>{const f=e.target.dataset.f;if(!f)return;tuFilter=f;document.querySelectorAll(\'#topupFilter .chip\').forEach(c=>c.classList.toggle(\'on\',c.dataset.f===f));renderTopups()});\nasync function submitTopup(){\n  const file=$(\'topupProof\').files[0];\n  const shown=Number($(\'topupAmount\').value||0);\n  if(!(shown>0))return toast(\'Enter a valid amount.\');\n  if(!file)return toast(\'Attach the payment screenshot.\');\n  if(!file.type.startsWith(\'image/\'))return toast(\'The proof must be an image.\');\n  if(file.size>5*1024*1024)return toast(\'Screenshot must be 5 MB or smaller.\');\n  const fd=new FormData();fd.append(\'amount\',String(fromDisp(shown)));fd.append(\'method\',$(\'topupMethod\').value);\n  fd.append(\'reference\',$(\'topupReference\').value);fd.append(\'proof\',file);\n  const r=await apiForm(\'/api/topups\',fd);\n  if(!r.ok)return toast(r.data.error||\'Could not send request.\');\n  $(\'topupAmount\').value=\'\';$(\'topupReference\').value=\'\';resetDrop();\n  toast(\'Top-up request sent to admin.\');await refresh(false);\n}\nconst badge=s=>\'<span class="badge \'+safe(s)+\'">\'+safe(s)+\'</span>\';\nfunction renderTopups(){\n  if(!S)return;\n  $(\'paymentInstructions\').textContent=(S.settings&&S.settings.paymentInstructions)||\'Admin has not added payment instructions yet.\';\n  $(\'walletCurBadge\').textContent=CUR;\n  const qa=CUR===\'LKR\'?[500,1000,2000,5000]:[5,10,20,50];\n  $(\'quickAmts\').innerHTML=qa.map(v=>\'<button type="button" class="chip" data-q="\'+v+\'">\'+(CUR===\'LKR\'?\'Rs \':\'$\')+v.toLocaleString(\'en-US\')+\'</button>\').join(\'\');\n  const mine=(S.topups||[]).filter(x=>x.user===S.name);\n  const sum=st=>mine.filter(x=>x.status===st).reduce((a,x)=>a+Number(x.amount||0),0);\n  $(\'walletAmt\').textContent=money(S.balance);\n  $(\'walletPending\').textContent=money(sum(\'pending\'));\n  $(\'walletApproved\').textContent=money(sum(\'approved\'));\n  $(\'walletKeys\').textContent=(S.myKeys||[]).length;\n  $(\'myTopupRows\').innerHTML=mine.length?mine.map(x=>\'<div class="tcard st-\'+safe(x.status)+\'"><div class="tc-top"><div class="tc-main"><b>\'+safe(money(x.amount))+\'</b><span class="muted">\'+safe(x.method)+\' · \'+safe(x.created)+\'</span></div>\'+badge(x.status)+\'</div>\'+\n    (x.reference?\'<div class="tc-meta">Ref: \'+safe(x.reference)+\'</div>\':\'\')+(x.admin_note&&x.status!==\'pending\'?\'<div class="tc-meta">\'+safe(x.admin_note)+\'</div>\':\'\')+\'</div>\').join(\'\'):\'<div class="empty">No top-up requests yet.</div>\';\n  if(S.role===\'admin\'){\n    const all=S.topups||[],pend=all.filter(x=>x.status===\'pending\');\n    const dot=$(\'topupPendingDot\');dot.textContent=pend.length;dot.style.display=pend.length?\'inline-grid\':\'none\';\n    const list=tuFilter===\'pending\'?pend:all;\n    $(\'topupAdminRows\').innerHTML=list.length?list.map(x=>\'<div class="tcard st-\'+safe(x.status)+\'"><div class="tc-top"><div class="tc-av">\'+safe((x.user||\'?\').charAt(0).toUpperCase())+\'</div><div class="tc-main"><b>\'+safe(x.user)+\'</b><span class="muted">\'+safe(x.method)+\' · \'+safe(x.created)+\'</span></div><div class="tc-amt">\'+safe(money(x.amount))+\'</div></div>\'+\n      \'<div class="tc-meta">\'+badge(x.status)+(x.reference?\' &nbsp;Ref: \'+safe(x.reference):\'\')+(x.admin_note?\' &nbsp;· \'+safe(x.admin_note):\'\')+\'</div>\'+\n      \'<div class="tc-actions"><button class="btn" data-proof="\'+safe(x.id)+\'">View proof</button>\'+(x.status===\'pending\'?\'<button class="btn primary" data-approve="\'+safe(x.id)+\'">Approve</button><button class="btn danger" data-reject="\'+safe(x.id)+\'">Reject</button>\':\'\')+\'</div></div>\').join(\'\'):\'<div class="empty">\'+(tuFilter===\'pending\'?\'No pending requests.\':\'No top-up requests.\')+\'</div>\';\n  }\n}\n\n/* ===== analytics (admin) ===== */\nlet anDays=30,anMetric=\'revenue\',anData=null;\nconst AN_ICON={purchase:\'🛒\',topup:\'➕\',deduct:\'➖\',login:\'🟢\',online:\'🟢\',logout:\'⚪\',failed_login:\'🔴\'};\nfunction shortT(t){try{return new Date(String(t).replace(\' \',\'T\')).toLocaleString(\'en-GB\',{day:\'2-digit\',month:\'short\',hour:\'2-digit\',minute:\'2-digit\'})}catch(e){return t||\'\'}}\nasync function loadAnalytics(days){\n  if(days)anDays=days;\n  document.querySelectorAll(\'#anRange .chip\').forEach(b=>b.classList.toggle(\'on\',+b.dataset.days===anDays));\n  $(\'anBody\').classList.add(\'loading\');\n  const r=await api(\'/api/admin/analytics?days=\'+anDays);\n  $(\'anBody\').classList.remove(\'loading\');\n  if(!r.ok)return toast(r.data.error||\'Could not load analytics.\');\n  anData=r.data;renderAnalytics();\n}\n$(\'anRange\').addEventListener(\'click\',e=>{const d=e.target.dataset.days;if(d)loadAnalytics(+d)});\nfunction barsSvg(vals,labels,chart){\n  const W=340,base=128,top=14,H=150,n=vals.length,gap=n>45?1:(n>14?2:5);\n  let bw=(W-gap*(n-1))/n;bw=Math.min(bw,n<=7?40:bw);\n  const total=n*bw+gap*(n-1),x0=(W-total)/2,max=Math.max.apply(null,vals.concat([0.000001]));\n  let g=\'<defs><linearGradient id="barg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b79cff"/><stop offset="1" stop-color="#6d28d9"/></linearGradient></defs>\';\n  [0.5,1].forEach(f=>{const y=base-f*(base-top);g+=\'<line x1="0" x2="\'+W+\'" y1="\'+y+\'" y2="\'+y+\'"/>\'});\n  vals.forEach((v,i)=>{const h=v>0?Math.max(3,v/max*(base-top)):1;g+=\'<rect class="bar" data-chart="\'+chart+\'" data-i="\'+i+\'" x="\'+(x0+i*(bw+gap)).toFixed(2)+\'" y="\'+(base-h).toFixed(2)+\'" width="\'+bw.toFixed(2)+\'" height="\'+h.toFixed(2)+\'" rx="\'+Math.min(3,bw/2).toFixed(1)+\'"/>\'});\n  labels.forEach(([i,t])=>{const x=x0+i*(bw+gap)+bw/2;g+=\'<text x="\'+x.toFixed(1)+\'" y="\'+(H-4)+\'" text-anchor="\'+(i===0?\'start\':(i===n-1?\'end\':\'middle\'))+\'">\'+safe(t)+\'</text>\'});\n  return \'<svg class="chart" viewBox="0 0 \'+W+\' \'+H+\'">\'+g+\'</svg>\';\n}\nfunction hbars(items,val,label,sub){\n  const max=Math.max.apply(null,items.map(val).concat([0.000001]));\n  return items.length?items.map(x=>\'<div class="hbar"><div class="hbar-top"><span>\'+safe(label(x))+\'</span><span>\'+sub(x)+\'</span></div><div class="hbar-track"><div class="hbar-fill" style="width:\'+Math.max(3,val(x)/max*100).toFixed(1)+\'%"></div></div></div>\').join(\'\'):\'<div class="empty">No data in this period.</div>\';\n}\nfunction anMetricVal(s){return anMetric===\'keys\'?s.keys:(anMetric===\'topups\'?s.topups:s.revenue)}\nfunction anFmt(v){return anMetric===\'keys\'?v+\' key\'+(v===1?\'\':\'s\'):money(v)}\nfunction renderAnalytics(){\n  const d=anData;if(!d)return;const t=d.totals,sr=d.series;\n  const dl=x=>{const dt=new Date(x+\'T00:00:00\');return dt.toLocaleDateString(\'en-GB\',{day:\'numeric\',month:\'short\'})};\n  const n=sr.length,lab=n===1?[[0,dl(sr[0].date)]]:[[0,dl(sr[0].date)],[Math.floor((n-1)/2),dl(sr[Math.floor((n-1)/2)].date)],[n-1,dl(sr[n-1].date)]];\n  const vals=sr.map(anMetricVal),sum=vals.reduce((a,b)=>a+b,0);\n  const hrs=d.hours,hLab=[[0,\'12am\'],[6,\'6am\'],[12,\'12pm\'],[18,\'6pm\'],[23,\'11pm\']];\n  const per=d.days===1?\'today\':\'in the last \'+d.days+\' days\';\n  const feed=d.feed.map(f=>{\n    const k=f.kind,amt=f.amount;\n    let txt;if(k===\'purchase\')txt=\'bought \'+safe(f.text);else if(k===\'topup\')txt=\'wallet +\'+safe(money(Math.abs(amt)))+(f.text?\' · \'+safe(f.text):\'\');else if(k===\'deduct\')txt=\'wallet −\'+safe(money(Math.abs(amt)))+(f.text?\' · \'+safe(f.text):\'\');\n    else if(k===\'login\')txt=\'signed in\';else if(k===\'online\')txt=\'came back online\';else if(k===\'logout\')txt=\'signed out\';else if(k===\'failed_login\')txt=\'failed login attempt\';else txt=safe(f.text||k);\n    const right=(k===\'purchase\'||k===\'topup\'||k===\'deduct\')?\'<div class="feed-amt \'+(amt<0?\'neg\':\'pos\')+\'">\'+(amt<0?\'−\':\'+\')+safe(money(Math.abs(amt)))+\'</div>\':\'\';\n    return \'<div class="feed-item"><div class="feed-ic">\'+(AN_ICON[k]||\'•\')+\'</div><div class="feed-main"><b>\'+safe(f.user)+\'</b> \'+txt+\'<small>\'+safe(shortT(f.time))+\'</small></div>\'+right+\'</div>\';\n  }).join(\'\')||\'<div class="empty">No activity yet.</div>\';\n  $(\'anBody\').innerHTML=\n   \'<div class="an-grid">\'+\n   \'<div class="an-card good"><small>Revenue</small><b>\'+safe(money(t.revenue))+\'</b><span>\'+t.orders+\' order\'+(t.orders===1?\'\':\'s\')+\'</span></div>\'+\n   \'<div class="an-card"><small>Keys sold</small><b>\'+t.keys+\'</b><span>\'+t.keysSoldAllTime+\' all time</span></div>\'+\n   \'<div class="an-card"><small>Wallet top-ups</small><b>\'+safe(money(t.topupApproved+t.topupManual))+\'</b><span>approved \'+safe(money(t.topupApproved))+\' · manual \'+safe(money(t.topupManual))+\'</span></div>\'+\n   \'<div class="an-card"><small>Logins</small><b>\'+t.logins+\'</b><span>\'+t.activeUsers+\' different user\'+(t.activeUsers===1?\'\':\'s\')+\'</span></div>\'+\n   \'<div class="an-card \'+(t.pendingCount?\'warn\':\'\')+\'"><small>Pending top-ups</small><b>\'+t.pendingCount+\'</b><span>\'+safe(money(t.pendingAmount))+\' waiting</span></div>\'+\n   \'<div class="an-card"><small>Reseller wallets</small><b>\'+safe(money(t.walletTotal))+\'</b><span>\'+t.resellers+\' reseller\'+(t.resellers===1?\'\':\'s\')+\'</span></div>\'+\n   \'<div class="an-card"><small>Keys in stock</small><b>\'+t.stockLeft+\'</b><span>\'+d.lowStock.length+\' running low</span></div>\'+\n   \'<div class="an-card good"><small>Online now</small><b>\'+d.online.length+\'</b><span>seen in last 3 min</span></div>\'+\n   \'</div>\'+\n   \'<div class="panel"><div class="sec-head"><h2>Sales trend</h2><div class="range" id="anMetric"><button type="button" class="chip\'+(anMetric===\'revenue\'?\' on\':\'\')+\'" data-m="revenue">Revenue</button><button type="button" class="chip\'+(anMetric===\'keys\'?\' on\':\'\')+\'" data-m="keys">Keys</button><button type="button" class="chip\'+(anMetric===\'topups\'?\' on\':\'\')+\'" data-m="topups">Top-ups</button></div></div>\'+\n   \'<div class="chart-cap" id="anCap">Total <b>\'+safe(anFmt(anMetric===\'keys\'?sum:sum))+\'</b> \'+per+\'. Tap a bar for the day.</div>\'+barsSvg(vals,lab,\'daily\')+\'</div>\'+\n   \'<div class="panel"><h2>Top products</h2>\'+hbars(d.products,x=>x.revenue,x=>x.name,x=>safe(money(x.revenue))+\' · \'+x.keys+\' key\'+(x.keys===1?\'\':\'s\'))+\'</div>\'+\n   \'<div class="panel"><h2>Top resellers</h2>\'+hbars(d.resellers,x=>x.revenue,x=>x.name,x=>safe(money(x.revenue))+\' · \'+x.orders+\' order\'+(x.orders===1?\'\':\'s\'))+\'</div>\'+\n   \'<div class="panel"><h2>Busy hours (Sri Lanka time)</h2><div class="chart-cap" id="anCapH">Tap a bar to see orders in that hour.</div>\'+barsSvg(hrs,hLab,\'hours\')+\'</div>\'+\n   \'<div class="panel"><h2>Top-up methods</h2>\'+hbars(d.methods,x=>x.amount,x=>x.name,x=>safe(money(x.amount))+\' · \'+x.count+\'×\')+\'</div>\'+\n   \'<div class="panel"><h2>Online now</h2>\'+(d.online.length?d.online.map(n=>\'<span class="online-chip">\'+safe(n)+\'</span>\').join(\'\'):\'<div class="empty">Nobody is online right now.</div>\')+\'</div>\'+\n   (d.lowStock.length?\'<div class="panel"><h2>Low stock</h2>\'+d.lowStock.map(x=>\'<div class="hbar-top" style="margin:8px 0"><span>\'+safe(x.product)+\' · \'+safe(x.duration)+\'</span><span class="\'+(x.count===0?\'neg\':\'\')+\'">\'+x.count+\' left</span></div>\').join(\'\')+\'</div>\':\'\')+\n   \'<div class="panel"><h2>Recent activity</h2>\'+feed+\'</div>\';\n}\n$(\'anBody\').addEventListener(\'click\',e=>{\n  const m=e.target.dataset&&e.target.dataset.m;\n  if(m&&e.target.closest(\'#anMetric\')){anMetric=m;renderAnalytics();return}\n  const bar=e.target.closest&&e.target.closest(\'.bar\');if(!bar||!anData)return;\n  const i=+bar.dataset.i;\n  document.querySelectorAll(\'#anBody .bar\').forEach(b=>b.classList.toggle(\'sel\',b===bar));\n  if(bar.dataset.chart===\'daily\'){\n    const s=anData.series[i],dt=new Date(s.date+\'T00:00:00\').toLocaleDateString(\'en-GB\',{weekday:\'short\',day:\'numeric\',month:\'short\'});\n    $(\'anCap\').innerHTML=\'<b>\'+safe(dt)+\'</b> · \'+safe(money(s.revenue))+\' · \'+s.keys+\' key\'+(s.keys===1?\'\':\'s\')+\' · \'+s.orders+\' order\'+(s.orders===1?\'\':\'s\')+\' · top-ups \'+safe(money(s.topups));\n  }else{\n    const h=i%12===0?12:i%12;$(\'anCapH\').innerHTML=\'<b>\'+h+(i<12?\' AM\':\' PM\')+\'</b> · \'+anData.hours[i]+\' order\'+(anData.hours[i]===1?\'\':\'s\');\n  }\n});\n\n/* ===== Discord alerts (admin) ===== */\nfunction renderDiscord(){\n  if(!S||S.role!==\'admin\'||!S.discord)return;\n  [[\'hookOrders\',\'orders\'],[\'hookOnline\',\'online\']].forEach(([id,k])=>{const el=$(id);if(document.activeElement!==el&&!el.dataset.dirty)el.value=S.discord[k]||\'\'});\n}\n[\'hookOrders\',\'hookOnline\'].forEach(id=>$(id).addEventListener(\'input\',()=>{$(id).dataset.dirty=\'1\'}));\nasync function saveDiscord(quiet){\n  const r=await api(\'/api/admin/discord\',{orders:$(\'hookOrders\').value.trim(),online:$(\'hookOnline\').value.trim()});\n  if(!r.ok){$(\'discordMsg\').textContent=r.data.error||\'Could not save.\';return false}\n  [\'hookOrders\',\'hookOnline\'].forEach(id=>delete $(id).dataset.dirty);\n  if(!quiet){$(\'discordMsg\').textContent=\'Saved.\';toast(\'Discord links saved.\')}\n  await refresh(true);return true;\n}\nasync function testDiscord(kind){\n  if(!(await saveDiscord(true)))return;\n  $(\'discordMsg\').textContent=\'Sending test…\';\n  const r=await api(\'/api/admin/discord/test\',{kind});\n  const msg=r.ok?\'Test sent. Check your Discord channel.\':(r.data.message||r.data.error||\'Test failed.\');\n  $(\'discordMsg\').textContent=msg;toast(msg);\n}\n\n/* ===== heartbeat: keeps "online now" accurate ===== */\nsetInterval(()=>{if(token&&current&&!document.hidden)api(\'/api/ping\',{})},60000);\ndocument.addEventListener(\'visibilitychange\',()=>{if(!document.hidden&&token&&current)api(\'/api/ping\',{})});\n\napplyCur();\n\n\nfunction saveFinPerms(){\n  const body={};\n  ["products","subs","keys","resellers","balance","prices"].forEach(k=>{body[k]=$("fp-"+k).checked});\n  api("/api/admin/financial-perms",body).then(r=>{\n    toast(r.ok?"Financial admin permissions saved.":(r.data.error||"Could not save."));\n    if(r.ok){["products","subs","keys","resellers","balance","prices"].forEach(k=>{$("fp-"+k).dataset.dirty=""});refresh(false)}\n  });\n}\nfunction applyRoleUI(){\n  if(!S||!current)return;\n  const role=S.role,isAdmin=role==="admin",isStaff=isAdmin||role==="financial",perms=S.perms||{};\n  document.querySelectorAll(".admin-only").forEach(x=>{x.style.display=isAdmin?"":"none"});\n  document.querySelectorAll(".staff-only").forEach(x=>{x.style.display=isStaff?"":"none"});\n  document.querySelectorAll(".reseller-only").forEach(x=>{x.style.display=role==="reseller"?"":"none"});\n  document.querySelectorAll("[data-perm]").forEach(x=>{x.style.display=(isAdmin||(role==="financial"&&perms[x.dataset.perm]))?"":"none"});\n  if(isAdmin){["products","subs","keys","resellers","balance","prices"].forEach(k=>{const el=$("fp-"+k);if(el&&!el.dataset.dirty)el.checked=!!perms[k]})}\n}\n\nfunction welcomeSplash(name){\n  const d=document.createElement("div");d.className="welcome-splash";\n  d.innerHTML=\'<div class="ws-inner"><div class="ws-logo">SHADOWXCHEATZZ</div><div class="ws-name">Welcome back, \'+safe(name||"")+\'</div><div class="ws-bar"><span></span></div></div>\';\n  document.body.appendChild(d);\n  setTimeout(()=>d.classList.add("out"),1300);\n  setTimeout(()=>d.remove(),1800);\n}\n\nconst VPS_TABS={buy:"vpsBuy",panel:"vpsPanelTab",manage:"vpsManage"};\nconst VPS_RATE=350;\nlet vpsIdx=null;\nfunction vpsTab(t){\n  Object.keys(VPS_TABS).forEach(k=>{$(VPS_TABS[k]).style.display=k===t?"":"none"});\n  document.querySelectorAll(".vps-tab").forEach(b=>b.classList.toggle("active",b.dataset.vtab===t));\n}\nfunction vpsFmtLeft(sec){\n  if(sec<=0)return "expired";\n  const d=Math.floor(sec/86400),h=Math.floor(sec%86400/3600),m=Math.floor(sec%3600/60),s=Math.floor(sec%60);\n  return (d?d+"d ":"")+String(h).padStart(2,"0")+"h "+String(m).padStart(2,"0")+"m "+String(s).padStart(2,"0")+"s";\n}\nsetInterval(()=>{document.querySelectorAll("[data-exp]").forEach(el=>{el.textContent=vpsFmtLeft(Number(el.dataset.exp)-Date.now()/1000)})},1000);\nfunction vpsPick(i){\n  vpsIdx=i;const p=S.vpsPlans[i];\n  $("vpsFormTitle").textContent="Order: "+p.name;\n  $("vpsGb").min=p.base_gb;$("vpsGb").value=p.base_gb;\n  $("vpsGbHint").textContent="Minimum "+p.base_gb+" GB. Extra GB: Rs "+Number(p.extra_gb_rs||0).toLocaleString()+" per GB per month.";\n  $("vpsForm").style.display="";\n  vpsCalc();\n  $("vpsForm").scrollIntoView({behavior:"smooth",block:"start"});\n}\nfunction vpsCalc(){\n  if(vpsIdx==null||!S||!S.vpsPlans[vpsIdx])return;\n  const p=S.vpsPlans[vpsIdx];\n  const months=Number($("vpsMonths").value||1),gb=Math.max(p.base_gb,Number($("vpsGb").value||p.base_gb));\n  const total=months*(Number(p.price_rs)+Math.max(0,gb-p.base_gb)*Number(p.extra_gb_rs||0));\n  $("vpsTotal").textContent="Rs "+Math.round(total).toLocaleString();\n}\nfunction vpsSubmit(){\n  if(vpsIdx==null){toast("Choose a plan first.");return}\n  const p=S.vpsPlans[vpsIdx];\n  const body={plan_id:p.id,months:Number($("vpsMonths").value),gb:Number($("vpsGb").value),vps_user:$("vpsUser").value.trim(),vps_pass:$("vpsPass").value};\n  api("/api/vps/order",body).then(r=>{\n    if(!r.ok){toast(r.data.error||"Could not submit.");return}\n    $("vpsPass").value="";\n    toast("Submitted. Waiting for admin approval.");\n    vpsTab("panel");\n    refresh(true);\n  });\n}\nfunction vpsOrderCard(o){\n  const left=o.expires?o.expires-Date.now()/1000:0;\n  let status;\n  if(o.status==="pending")status=\'<span class="vps-pill pend">Pending admin approval</span>\';\n  else if(o.status==="active")status=\'<button class="vps-active" type="button">Active &middot; <span data-exp="\'+o.expires+\'">\'+vpsFmtLeft(left)+\'</span> left</button>\';\n  else if(o.status==="expired")status=\'<span class="vps-pill off">Expired</span>\';\n  else status=\'<span class="vps-pill rej">\'+safe(o.status)+\'</span>\';\n  let action="";\n  if(o.status==="active")action=S.vpsPanelUrl?\'<a class="btn primary wide" href="\'+safe(S.vpsPanelUrl)+\'" target="_blank" rel="noopener" style="display:block;text-align:center;margin-top:12px">Open VPS panel</a>\':\'<div class="muted" style="margin-top:12px">VPS panel link will be added soon.</div>\';\n  return \'<div class="vps-card"><div class="vps-top"><b>\'+safe(o.plan_name)+\'</b><span class="muted">\'+o.gb+\' GB</span></div>\'\n    +\'<div style="margin:12px 0">\'+status+\'</div>\'\n    +\'<div class="vps-cred">Username: <b>\'+safe(o.vps_user)+\'</b></div>\'\n    +\'<div class="vps-cred">Password: <b>\'+safe(o.vps_pass)+\'</b></div>\'\n    +\'<div class="muted" style="font-size:13px">\'+o.months+\' month(s) &middot; Rs \'+Math.round(Number(o.total)*VPS_RATE).toLocaleString()+\' &middot; \'+safe(o.created)+\'</div>\'\n    +action+\'</div>\';\n}\nfunction renderVps(){\n  if(!S||!$("vpsPlans"))return;\n  const plans=S.vpsPlans||[];\n  $("vpsPlans").innerHTML=plans.length?plans.map((p,i)=>\n    \'<div class="vps-card"><div class="vps-top"><b>\'+safe(p.name)+\'</b><span class="muted">\'+p.base_gb+\' GB</span></div>\'\n    +\'<div class="vps-price">Rs \'+Number(p.price_rs).toLocaleString()+\'<small> / month</small></div>\'\n    +\'<ul class="vps-specs">\'+[p.cpu,p.ram,p.disk,p.bandwidth].filter(Boolean).map(x=>\'<li>\'+safe(x)+\'</li>\').join("")+\'</ul>\'\n    +\'<button class="btn primary wide" type="button" onclick="vpsPick(\'+i+\')">Choose \'+safe(p.name)+\'</button></div>\'\n  ).join(""):\'<div class="muted">No VPS plans yet.</div>\';\n  const orders=S.vpsOrders||[];\n  $("vpsMine").innerHTML=orders.length?orders.map(vpsOrderCard).join(""):\'<div class="muted">No VPS orders yet. Buy one from the Buy VPS tab.</div>\';\n  if(S.role==="admin")renderVpsManage();\n}\nfunction renderVpsManage(){\n  $("vpsAdminPlans").innerHTML=(S.vpsPlans||[]).map((p,i)=>\n    \'<div class="vps-row"><span>\'+safe(p.name)+\' &middot; \'+p.base_gb+\' GB &middot; Rs \'+Number(p.price_rs).toLocaleString()+\' (+Rs \'+Number(p.extra_gb_rs||0).toLocaleString()+\'/GB)</span><button class="btn" type="button" onclick="vpsDeletePlan(\'+i+\')">Delete</button></div>\'\n  ).join("")||\'<div class="muted">No plans yet.</div>\';\n  $("vpsAdminOrders").innerHTML=(S.vpsOrders||[]).map((o,i)=>\n    \'<div class="vps-row"><span>\'+safe(o.user)+\' &middot; \'+safe(o.plan_name)+\' &middot; \'+o.months+\' mo &middot; \'+o.gb+\' GB &middot; <b>\'+safe(o.status)+\'</b></span>\'\n    +(o.status==="pending"?\'<span><button class="btn primary" type="button" onclick="vpsApprove(\'+i+\')">Approve</button> <button class="btn" type="button" onclick="vpsReject(\'+i+\')">Reject</button></span>\':\'\')+\'</div>\'\n  ).join("")||\'<div class="muted">No orders yet.</div>\';\n  if(document.activeElement!==$("vpsPanelUrlIn"))$("vpsPanelUrlIn").value=S.vpsPanelUrl||"";\n}\nfunction vpsAddPlan(){\n  const body={name:$("vpsPName").value.trim(),base_gb:$("vpsPGb").value,price_rs:$("vpsPPrice").value,extra_gb_rs:$("vpsPExtra").value||0,cpu:$("vpsPCpu").value,ram:$("vpsPRam").value,disk:$("vpsPDisk").value,bandwidth:$("vpsPBw").value};\n  api("/api/vps/plans",body).then(r=>{\n    toast(r.ok?"Plan saved.":(r.data.error||"Could not save."));\n    if(r.ok)["vpsPName","vpsPGb","vpsPPrice","vpsPExtra","vpsPCpu","vpsPRam","vpsPDisk","vpsPBw"].forEach(id=>{$(id).value=""});\n    refresh(true);\n  });\n}\nfunction vpsDeletePlan(i){\n  const p=S.vpsPlans[i];\n  if(!confirm("Delete plan "+p.name+"?"))return;\n  api("/api/vps/plans/"+p.id,undefined,"DELETE").then(r=>{toast(r.ok?"Plan deleted.":(r.data.error||"Could not delete.")); refresh(true)});\n}\nfunction vpsApprove(i){\n  const o=S.vpsOrders[i];\n  api("/api/vps/orders/"+o.id+"/approve",{}).then(r=>{toast(r.ok?"Approved. Timer started.":(r.data.error||"Could not approve.")); refresh(true)});\n}\nfunction vpsReject(i){\n  const o=S.vpsOrders[i];\n  if(!confirm("Reject this order and refund the customer?"))return;\n  api("/api/vps/orders/"+o.id+"/reject",{}).then(r=>{toast(r.ok?"Order rejected and refunded.":(r.data.error||"Could not reject.")); refresh(true)});\n}\nfunction vpsSaveUrl(){\n  api("/api/vps/settings",{panel_url:$("vpsPanelUrlIn").value.trim()}).then(r=>{toast(r.ok?"Panel link saved.":(r.data.error||"Could not save.")); refresh(true)});\n}\nfunction notifyNew(){\n  if(!S||!S.notifications||!S.notifications.length)return;\n  const list=S.notifications;S.notifications=[];\n  list.forEach(n=>toast(n.message));\n  api("/api/notifications/read",{});\n}\n</script>\n</body>\n</html>\n'

def tx():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return closing(c)

def money(x):
    return round(float(x or 0), 6)

def now_sl():
    return datetime.now(SL_TZ)

def sl_stamp():
    return now_sl().strftime('%Y-%m-%d %H:%M')

def lkr(usd):
    return 'Rs {:,.2f}'.format(float(usd or 0) * USD_LKR_RATE)

def init_db():
    with tx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, pass TEXT, role TEXT, coins REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS prices(reseller TEXT, product TEXT, duration TEXT, amount REAL,
            PRIMARY KEY(reseller, product, duration));
        CREATE TABLE IF NOT EXISTS inventory(id TEXT PRIMARY KEY, product TEXT, duration TEXT, key TEXT);
        CREATE TABLE IF NOT EXISTS assigned(id TEXT PRIMARY KEY, product TEXT, duration TEXT, key TEXT,
            owner TEXT, date TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT, created INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS products(name TEXT PRIMARY KEY, pos INTEGER);
        CREATE TABLE IF NOT EXISTS durations(label TEXT PRIMARY KEY, amount INTEGER, unit TEXT,
            price REAL, pos INTEGER);
        CREATE TABLE IF NOT EXISTS product_prices(product TEXT, duration TEXT, price REAL,
            PRIMARY KEY(product, duration));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS transactions(id TEXT PRIMARY KEY, time TEXT, user TEXT, kind TEXT,
            amount REAL, product TEXT, duration TEXT, qty INTEGER, by TEXT, keys TEXT, balance REAL, note TEXT);
        CREATE TABLE IF NOT EXISTS topup_requests(id TEXT PRIMARY KEY, user TEXT, amount REAL, method TEXT,
            reference TEXT, status TEXT DEFAULT 'pending', created TEXT, screenshot BLOB,
            screenshot_name TEXT, screenshot_type TEXT, reviewed_by TEXT, reviewed_at TEXT, admin_note TEXT);
        CREATE TABLE IF NOT EXISTS support_tickets(id TEXT PRIMARY KEY, user TEXT, subject TEXT, category TEXT,
            status TEXT DEFAULT 'open', created TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS support_messages(id TEXT PRIMARY KEY, ticket_id TEXT, sender TEXT,
            role TEXT, message TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, user TEXT, role TEXT,
            event TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS downloads(id TEXT PRIMARY KEY, title TEXT, product TEXT, url TEXT,
            file_data BLOB, file_name TEXT, file_type TEXT, created TEXT);
        """)
        try:
            c.execute('ALTER TABLE sessions ADD COLUMN created INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
        try:
            c.execute('ALTER TABLE users ADD COLUMN plain TEXT DEFAULT ""')
        except sqlite3.OperationalError:
            pass
        if not c.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
            admin_user = os.environ.get('ADMIN_USER', '').strip() or DEFAULT_ADMIN_USER
            env_pass = os.environ.get('ADMIN_PASS', '')
            admin_hash = generate_password_hash(env_pass) if env_pass else DEFAULT_ADMIN_PASS_HASH
            c.execute('INSERT INTO users(name, pass, role, coins) VALUES(?,?,?,?)', (admin_user, admin_hash, 'admin', 0))
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('payment_instructions','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('support_email','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('discord_hook_orders','')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('discord_hook_online','')")
        c.commit()

init_db()

def body():
    return request.get_json(silent=True) or {}

def current_user():
    t = request.headers.get('X-Token', '')
    if not t:
        return None
    with tx() as c:
        r = c.execute('SELECT s.token, s.created, u.name, u.role FROM sessions s '
                      'JOIN users u ON u.name = s.name WHERE s.token = ?', (t,)).fetchone()
        if not r:
            return None
        if int(time.time()) - int(r['created'] or 0) > SESSION_SECONDS:
            c.execute('DELETE FROM sessions WHERE token = ?', (t,))
            c.commit()
            return None
        return r

def need(role=None):
    u = current_user()
    if not u:
        return None, (jsonify({'error': 'Please sign in again.'}), 401)
    if role and u['role'] != role:
        return None, (jsonify({'error': 'Not allowed.'}), 403)
    return u, None

PERM_KEYS = ['products', 'subs', 'keys', 'resellers', 'balance', 'prices']
DEFAULT_FIN_PERMS = {'products': True, 'subs': True, 'keys': False, 'resellers': False, 'balance': False, 'prices': False}

def fin_perms(c):
    row = c.execute("SELECT value FROM settings WHERE key='financial_perms'").fetchone()
    try:
        saved = json.loads(row['value']) if row and row['value'] else {}
    except Exception:
        saved = {}
    return {k: bool(saved.get(k, DEFAULT_FIN_PERMS[k])) for k in PERM_KEYS}

def need_perm(perm):
    u, err = need()
    if err:
        return None, err
    if u['role'] == 'admin':
        return u, None
    if u['role'] == 'financial':
        with tx() as c:
            if fin_perms(c)[perm]:
                return u, None
    return None, (jsonify({'error': 'Your financial admin account is not allowed to do this.'}), 403)

def price_for(c, reseller, product, duration):
    r = c.execute('SELECT amount FROM prices WHERE reseller=? AND product=? AND duration=?',
                  (reseller, product, duration)).fetchone()
    if r:
        return money(r['amount'])
    p = c.execute('SELECT price FROM product_prices WHERE product=? AND duration=?',
                  (product, duration)).fetchone()
    return money(p['price']) if p else None

def price_map(c, reseller):
    return {f"{p['product']}|{p['duration']}": money(p['amount']) for p in
            c.execute('SELECT product, duration, amount FROM prices WHERE reseller=?', (reseller,))}

def catalog(c):
    products = [r['name'] for r in c.execute('SELECT name FROM products ORDER BY pos, name')]
    details = [dict(r) for r in c.execute('SELECT label, amount, unit, price FROM durations ORDER BY pos, rowid')]
    details.sort(key=lambda d: (UNITS.index(d['unit']) if d['unit'] in UNITS else 99, d['amount'] or 0))
    return products, details

def valid_pair(c, product, duration):
    return (c.execute('SELECT 1 FROM products WHERE name = ?', (product,)).fetchone() is not None
            and c.execute('SELECT 1 FROM durations WHERE label = ?', (duration,)).fetchone() is not None)

def build_label(amount, unit):
    if unit not in UNITS:
        raise ValueError('bad unit')
    if unit == 'Lifetime':
        return 'Lifetime', 0
    n = int(amount)
    if n < 1 or n > 9999:
        raise ValueError('bad amount')
    return f"{n} {unit}" + ('' if n == 1 else 's'), n

def record_tx(c, user, kind, amount, by, product='', duration='', qty=0, keys='', note=''):
    bal = c.execute('SELECT coins FROM users WHERE name = ?', (user,)).fetchone()['coins']
    c.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
              (uuid.uuid4().hex, sl_stamp(), user, kind, money(amount),
               product, duration, qty, by, keys, money(bal), note))


# ---------- Discord notifications (2 webhooks) ----------
HOOK_KEYS = {'orders': 'discord_hook_orders', 'online': 'discord_hook_online'}
HOOK_RE = re.compile(r'^https://(?:(?:ptb|canary)\.)?(?:discord|discordapp)\.com/api(?:/v\d+)?/webhooks/\d+/[\w-]+/?$')
COLORS = {'green': 0x22C55E, 'red': 0xFF3B5C, 'purple': 0x8B5CF6, 'amber': 0xF59E0B, 'blue': 0x38BDF8, 'grey': 0x94A3B8}

def sl_pretty():
    return now_sl().strftime('%a %d %b %Y, %I:%M:%S %p') + ' (Sri Lanka)'

def get_hook(kind):
    try:
        with tx() as c:
            r = c.execute('SELECT value FROM settings WHERE key=?', (HOOK_KEYS[kind],)).fetchone()
        return (r['value'] if r else '') or ''
    except Exception:
        return ''

def _post_hook(hook, payload):
    req = urllib.request.Request(hook, data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': 'DiscordBot (shadowx-dashboard, 1.0)'})
    urllib.request.urlopen(req, timeout=8).read()

def discord_send(kind, title, fields, color='purple', sync=False):
    """Send one embed. Runs in a background thread so the dashboard never waits on Discord."""
    hook = get_hook(kind)
    if not hook:
        return (False, 'No webhook saved.') if sync else None
    fields = list(fields) + [('🕒 Time', sl_pretty())]
    payload = {'username': 'ShadowXcheatZz Dashboard',
               'embeds': [{'title': title, 'color': COLORS.get(color, COLORS['purple']),
                           'fields': [{'name': n, 'value': (str(v) or '-')[:900], 'inline': i}
                                      for n, v, i in [(f[0], f[1], (f[2] if len(f) > 2 else True)) for f in fields]]}]}
    if sync:
        try:
            _post_hook(hook, payload)
            return True, 'Sent.'
        except Exception as e:
            return False, 'Discord refused the message: ' + str(e)[:120]
    def run():
        try:
            _post_hook(hook, payload)
        except Exception as e:
            app.logger.warning('Discord webhook failed: %s', e)
    threading.Thread(target=run, daemon=True).start()

def log_activity(user, role, event, detail=''):
    try:
        with tx() as c:
            c.execute('INSERT INTO activity(time,user,role,event,detail) VALUES(?,?,?,?,?)',
                      (sl_stamp(), user, role, event, detail[:200]))
            c.execute('DELETE FROM activity WHERE id < (SELECT MAX(id) FROM activity) - 5000')
            c.commit()
    except Exception as e:
        app.logger.warning('activity log failed: %s', e)

def touch_presence(name, role):
    """Mark the user as seen; announce them if they were away (or never seen since the server started)."""
    now = time.time()
    last = LAST_SEEN.get(name)
    LAST_SEEN[name] = now
    if last is None or now - last > AWAY_SECONDS:
        log_activity(name, role, 'online', 'Opened the dashboard')
        discord_send('online', '🟢 ' + name + ' is online',
                     [('👤 User', name), ('🎭 Role', role.title()), ('📍 Status', 'Using the dashboard now')], 'green')

def is_maintenance(c):
    r = c.execute("SELECT value FROM settings WHERE key='maintenance'").fetchone()
    return bool(r and r['value'] == '1')

@app.route('/api/status')
def status():
    with tx() as c:
        return jsonify({'maintenance': is_maintenance(c)})

@app.route('/api/maintenance', methods=['POST'])
def set_maintenance():
    u, err = need('admin')
    if err:
        return err
    on = bool(body().get('on'))
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('maintenance', '1' if on else '0'))
        c.commit()
    discord_send('orders', '🛠️ Maintenance ' + ('ON' if on else 'OFF'), [('🛡️ By', u['name'])], 'amber' if on else 'green')
    return jsonify({'ok': True, 'maintenance': on})

@app.route('/')
def index():
    html = INDEX_HTML
    if html is None:
        with open(os.path.join(BASE, 'index.html'), encoding='utf-8') as f:
            html = f.read()
    return Response(html, mimetype='text/html')

@app.route('/api/login', methods=['POST'])
def login():
    d = body()
    name = (d.get('name') or '').strip()
    pw = d.get('pass') or ''
    with tx() as c:
        u = c.execute('SELECT * FROM users WHERE lower(name) = lower(?)', (name,)).fetchone()
        if not u or not check_password_hash(u['pass'], pw):
            log_activity(name[:60] or '?', '', 'failed_login', 'Wrong username or password')
            discord_send('online', '🔴 Failed login attempt',
                         [('👤 Username tried', name[:60] or '(empty)'), ('⚠️ Result', 'Wrong username or password')], 'red')
            return jsonify({'error': 'Incorrect username or password.'}), 401
        token = secrets.token_urlsafe(24)
        c.execute('INSERT INTO sessions VALUES(?,?,?)', (token, u['name'], int(time.time())))
        c.commit()
    LAST_SEEN[u['name']] = time.time()
    log_activity(u['name'], u['role'], 'login', 'Signed in')
    discord_send('online', '🟢 ' + u['name'] + ' is online',
                 [('👤 User', u['name']), ('🎭 Role', u['role'].title()), ('📍 Status', 'Just logged in and is using the site')], 'green')
    return jsonify({'token': token, 'name': u['name'], 'role': u['role'], 'expiresIn': SESSION_SECONDS})

@app.route('/api/logout', methods=['POST'])
def logout():
    who = current_user()
    with tx() as c:
        c.execute('DELETE FROM sessions WHERE token = ?', (request.headers.get('X-Token', ''),))
        c.commit()
    if who:
        LAST_SEEN.pop(who['name'], None)
        log_activity(who['name'], who['role'], 'logout', 'Signed out')
        discord_send('online', '⚪ ' + who['name'] + ' went offline',
                     [('👤 User', who['name']), ('🎭 Role', who['role'].title()), ('📍 Status', 'Logged out')], 'grey')
    return jsonify({'ok': True})

@app.route('/api/ping', methods=['POST'])
def ping():
    u, err = need()
    if err:
        return err
    touch_presence(u['name'], u['role'])
    with tx() as c:
        m = is_maintenance(c)
    return jsonify({'ok': True, 'maintenance': m})

def init_vps():
    with tx() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS vps_plans(id TEXT PRIMARY KEY, name TEXT, base_gb INTEGER, price_rs REAL, extra_gb_rs REAL,
            cpu TEXT, ram TEXT, disk TEXT, bandwidth TEXT, pos INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS vps_orders(id TEXT PRIMARY KEY, user TEXT, plan_id TEXT, plan_name TEXT, vps_user TEXT,
            vps_pass TEXT, months INTEGER, gb INTEGER, total REAL, status TEXT, created TEXT, starts INTEGER DEFAULT 0,
            expires INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, user TEXT, message TEXT, created TEXT, read INTEGER DEFAULT 0);
        """)

init_vps()

@app.route('/api/vps/plans', methods=['POST'])
def save_vps_plan():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = str(d.get('name') or '').strip()[:60]
    try:
        base_gb = int(d.get('base_gb'))
        price = float(d.get('price_rs'))
        extra = float(d.get('extra_gb_rs') or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter valid numbers for GB and price.'}), 400
    if not name or base_gb < 1 or price < 0 or extra < 0:
        return jsonify({'error': 'Plan name, GB and price are required.'}), 400
    pid = str(d.get('id') or '').strip() or uuid.uuid4().hex
    with tx() as c:
        pos = c.execute('SELECT COALESCE(MAX(pos), 0) + 1 FROM vps_plans').fetchone()[0]
        c.execute('INSERT INTO vps_plans VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                  'name=excluded.name, base_gb=excluded.base_gb, price_rs=excluded.price_rs, extra_gb_rs=excluded.extra_gb_rs, '
                  'cpu=excluded.cpu, ram=excluded.ram, disk=excluded.disk, bandwidth=excluded.bandwidth',
                  (pid, name, base_gb, price, extra, str(d.get('cpu') or '')[:40], str(d.get('ram') or '')[:40],
                   str(d.get('disk') or '')[:40], str(d.get('bandwidth') or '')[:40], pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/plans/<path:pid>', methods=['DELETE'])
def delete_vps_plan(pid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        c.execute('DELETE FROM vps_plans WHERE id = ?', (pid,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/order', methods=['POST'])
def vps_order():
    u, err = need()
    if err:
        return err
    d = body()
    with tx() as c:
        plan = c.execute('SELECT * FROM vps_plans WHERE id = ?', (str(d.get('plan_id') or ''),)).fetchone()
        if not plan:
            return jsonify({'error': 'Choose a VPS plan.'}), 400
        try:
            months = int(d.get('months'))
            gb = int(d.get('gb'))
        except (TypeError, ValueError):
            return jsonify({'error': 'Choose months and GB.'}), 400
        if not 1 <= months <= 12:
            return jsonify({'error': 'Months must be 1 to 12.'}), 400
        if gb < plan['base_gb'] or gb > plan['base_gb'] + 1000:
            return jsonify({'error': f"GB must be between {plan['base_gb']} and {plan['base_gb'] + 1000}."}), 400
        vps_user = str(d.get('vps_user') or '').strip()
        vps_pass = str(d.get('vps_pass') or '')
        if not re.fullmatch(r'[A-Za-z0-9_]{3,32}', vps_user):
            return jsonify({'error': 'Username: 3-32 letters, numbers or _.'}), 400
        if len(vps_pass) < 6 or len(vps_pass) > 64:
            return jsonify({'error': 'Password must be 6-64 characters.'}), 400
        extra_gb = gb - plan['base_gb']
        total_rs = months * (plan['price_rs'] + extra_gb * (plan['extra_gb_rs'] or 0))
        total = money(total_rs / USD_LKR_RATE)
        me = c.execute('SELECT coins FROM users WHERE name = ?', (u['name'],)).fetchone()
        if money(me['coins']) < total:
            return jsonify({'error': 'Insufficient balance. Required: ' + lkr(total), 'required': total}), 400
        oid = uuid.uuid4().hex
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (total, u['name']))
        record_tx(c, u['name'], 'vps', -total, u['name'], plan['name'], f'{months} month(s)', 1, f'{gb} GB')
        c.execute('INSERT INTO vps_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,0,0)',
                  (oid, u['name'], plan['id'], plan['name'], vps_user, vps_pass, months, gb, total, 'pending', sl_stamp()))
        c.commit()
    return jsonify({'ok': True, 'id': oid, 'total': total})

@app.route('/api/vps/orders/<path:oid>/approve', methods=['POST'])
def vps_approve(oid):
    u, err = need('admin')
    if err:
        return err
    d = body()
    with tx() as c:
        o = c.execute('SELECT * FROM vps_orders WHERE id = ?', (oid,)).fetchone()
        if not o:
            return jsonify({'error': 'Order not found.'}), 404
        if o['status'] != 'pending':
            return jsonify({'error': 'This order is not pending.'}), 400
        try:
            months = max(1, min(60, int(d.get('months') or o['months'])))
        except (TypeError, ValueError):
            months = o['months']
        start = int(time.time())
        expires = start + months * 30 * 86400
        c.execute("UPDATE vps_orders SET status = 'active', starts = ?, expires = ?, months = ? WHERE id = ?",
                  (start, expires, months, oid))
        c.execute('INSERT INTO notifications VALUES(?,?,?,?,0)',
                  (uuid.uuid4().hex, o['user'], f"Your {o['plan_name']} VPS is active. Open the VPS page to log in to your VPS panel.", sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/orders/<path:oid>/reject', methods=['POST'])
def vps_reject(oid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        o = c.execute('SELECT * FROM vps_orders WHERE id = ?', (oid,)).fetchone()
        if not o:
            return jsonify({'error': 'Order not found.'}), 404
        if o['status'] != 'pending':
            return jsonify({'error': 'Only pending orders can be rejected.'}), 400
        c.execute("UPDATE vps_orders SET status = 'rejected' WHERE id = ?", (oid,))
        c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (o['total'], o['user']))
        record_tx(c, o['user'], 'refund', o['total'], 'admin', o['plan_name'], f"{o['months']} month(s)", 1, 'VPS order rejected')
        c.execute('INSERT INTO notifications VALUES(?,?,?,?,0)',
                  (uuid.uuid4().hex, o['user'], f"Your {o['plan_name']} VPS order was rejected and refunded to your balance.", sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/vps/settings', methods=['POST'])
def save_vps_settings():
    u, err = need('admin')
    if err:
        return err
    url = str(body().get('panel_url') or '').strip()
    if url and not re.match(r'^https?://', url):
        return jsonify({'error': 'Link must start with https://'}), 400
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('vps_panel_url', ?)", (url,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/notifications/read', methods=['POST'])
def read_notifications():
    u, err = need()
    if err:
        return err
    with tx() as c:
        c.execute('UPDATE notifications SET read = 1 WHERE user = ?', (u['name'],))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/state')
def state():
    u, err = need()
    if err:
        return err
    touch_presence(u['name'], u['role'])
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        products, details = catalog(c)
        out = {'name': me['name'], 'role': me['role'], 'balance': money(me['coins']),
               'productPrices': [dict(r) for r in c.execute('SELECT product, duration, price FROM product_prices')],
               'products': products,
               'durations': [d['label'] for d in details], 'durationDetails': details, 'units': UNITS,
               'prices': price_map(c, me['name']),
               'myKeys': [dict(r) for r in c.execute(
                   'SELECT product, duration, key, owner, date FROM assigned WHERE owner = ? ORDER BY rowid DESC',
                   (me['name'],))],
               'myTransactions': [dict(r) for r in c.execute(
                   'SELECT * FROM transactions WHERE user = ? ORDER BY rowid DESC LIMIT 200', (me['name'],))]}
        subs = {}
        for r in c.execute('SELECT product, duration FROM product_prices'):
            subs.setdefault(r['product'], []).append(r['duration'])
        out['productSubs'] = subs
        out['maintenance'] = is_maintenance(c)
        out['perms'] = fin_perms(c)
        c.execute("UPDATE vps_orders SET status = 'expired' WHERE status = 'active' AND expires < ?", (int(time.time()),))
        c.commit()
        out['vpsPlans'] = [dict(r) for r in c.execute('SELECT * FROM vps_plans ORDER BY pos, name')]
        vq = 'SELECT id, user, plan_id, plan_name, vps_user, vps_pass, months, gb, total, status, created, starts, expires FROM vps_orders '
        if me['role'] == 'admin':
            out['vpsOrders'] = [dict(r) for r in c.execute(vq + 'ORDER BY created DESC LIMIT 300')]
        else:
            out['vpsOrders'] = [dict(r) for r in c.execute(vq + 'WHERE user = ? ORDER BY created DESC', (me['name'],))]
        row = c.execute("SELECT value FROM settings WHERE key = 'vps_panel_url'").fetchone()
        out['vpsPanelUrl'] = row['value'] if row else ''
        out['notifications'] = [dict(r) for r in c.execute(
            'SELECT id, message FROM notifications WHERE user = ? AND read = 0 ORDER BY created', (me['name'],))]
        cfg = {r['key']: r['value'] for r in c.execute("SELECT key,value FROM settings WHERE key IN ('payment_instructions','support_email')")}
        out['settings'] = {'paymentInstructions': cfg.get('payment_instructions',''), 'supportEmail': cfg.get('support_email','')}
        out['topups'] = [dict(r) for r in c.execute(
            'SELECT id,user,amount,method,reference,status,created,reviewed_by,reviewed_at,admin_note FROM topup_requests ' +
            ('' if me['role'] == 'admin' else 'WHERE user = ? ') + 'ORDER BY rowid DESC LIMIT 100',
            (() if me['role'] == 'admin' else (me['name'],)))]
        out['downloads'] = [dict(r) for r in c.execute(
            'SELECT id,title,product,url,file_name,created,CASE WHEN file_data IS NULL THEN 0 ELSE 1 END AS has_file FROM downloads ORDER BY rowid DESC')]
        tickets = c.execute('SELECT * FROM support_tickets ' + ('' if me['role'] == 'admin' else 'WHERE user = ? ') + 'ORDER BY updated DESC LIMIT 100',
                            (() if me['role'] == 'admin' else (me['name'],))).fetchall()
        out['supportTickets'] = []
        for ticket in tickets:
            item = dict(ticket)
            item['messages'] = [dict(m) for m in c.execute('SELECT sender,role,message,created FROM support_messages WHERE ticket_id=? ORDER BY rowid', (ticket['id'],))]
            out['supportTickets'].append(item)
        if me['role'] in ('admin', 'financial'):
            out['discord'] = {}
            for k, key in HOOK_KEYS.items():
                row = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
                out['discord'][k] = (row['value'] if row else '') or ''
            out['admins'] = [{'name': r['name'], 'role': r['role']} for r in c.execute("SELECT name, role FROM users WHERE role IN ('admin','financial') ORDER BY rowid")]
            out['allKeys'] = [dict(r) for r in c.execute(
                'SELECT product, duration, key, owner, date FROM assigned ORDER BY rowid DESC')]
            out['transactions'] = [dict(r) for r in c.execute(
                'SELECT * FROM transactions ORDER BY rowid DESC LIMIT 1000')]
            out['inventory'] = [dict(r) for r in c.execute(
                'SELECT product, duration, COUNT(*) AS count FROM inventory GROUP BY product, duration')]
            out['inventoryTotal'] = c.execute('SELECT COUNT(*) n FROM inventory').fetchone()['n']
            out['assignedTotal'] = c.execute('SELECT COUNT(*) n FROM assigned').fetchone()['n']
            out['resellers'] = [{'name': r['name'], 'balance': money(r['coins']), 'password': r['plain'] or '',
                                 'prices': price_map(c, r['name'])}
                                for r in c.execute("SELECT name, coins, plain FROM users WHERE role='reseller' ORDER BY rowid")]
    if u['role'] != 'admin':
        for k in ('discord', 'admins', 'transactions'):
            out.pop(k, None)
    return jsonify(out)

@app.route('/api/stock', methods=['POST'])
def add_stock():
    u, err = need_perm('keys')
    if err:
        return err
    d = body()
    lines = [k.strip() for k in (d.get('keys') or []) if k and str(k).strip()]
    if not lines:
        return jsonify({'error': 'Paste at least one existing key.'}), 400
    added = 0
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        seen = {r['key'].lower() for r in c.execute('SELECT key FROM inventory')}
        seen |= {r['key'].lower() for r in c.execute('SELECT key FROM assigned')}
        for key in lines:
            if key.lower() in seen:
                continue
            seen.add(key.lower())
            c.execute('INSERT INTO inventory VALUES(?,?,?,?)', (uuid.uuid4().hex, d['product'], d['duration'], key))
            added += 1
        c.commit()
    if added:
        discord_send('orders', '📦 Stock added', [('📦 Product', d['product']), ('⏳ Subscription', d['duration']),
                                                 ('🔢 Keys added', added), ('🛡️ By', u['name'])], 'blue')
    return jsonify({'added': added})

@app.route('/api/assign', methods=['POST'])
def assign():
    u, err = need()
    if err:
        return err
    d = body()
    product, duration = d.get('product'), d.get('duration')
    try:
        qty = max(1, min(20, int(d.get('qty') or 1)))
    except (TypeError, ValueError):
        qty = 1
    with tx() as c:
        if u['role'] != 'admin' and is_maintenance(c):
            return jsonify({'error': 'The site is under maintenance. Please try again later.', 'maintenance': True}), 503
        if not valid_pair(c, product, duration):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        price = price_for(c, me['name'], product, duration)
        if price is None:
            return jsonify({'error': 'No price is set for this product and subscription yet.'}), 400
        avail = c.execute('SELECT * FROM inventory WHERE product=? AND duration=? ORDER BY rowid',
                          (product, duration)).fetchall()
        if len(avail) < qty:
            return jsonify({'error': f'Not enough keys in stock. Available: {len(avail)}'}), 400
        total = money(price * qty)
        if money(me['coins']) < total:
            return jsonify({'error': 'Insufficient balance. Required: ' + lkr(total), 'required': total}), 400
        now = sl_stamp()
        out = []
        for row in avail[:qty]:
            c.execute('INSERT INTO assigned VALUES(?,?,?,?,?,?)',
                      (uuid.uuid4().hex, row['product'], row['duration'], row['key'], me['name'], now))
            c.execute('DELETE FROM inventory WHERE id = ?', (row['id'],))
            out.append(row['key'])
        c.execute('UPDATE users SET coins = coins - ? WHERE name = ?', (total, me['name']))
        record_tx(c, me['name'], 'purchase', -total, me['name'], product, duration, qty, '\n'.join(out))
        c.commit()
        bal = money(c.execute('SELECT coins FROM users WHERE name = ?', (me['name'],)).fetchone()['coins'])
    discord_send('orders', '🛒 Key purchased', [
        ('👤 User', me['name']), ('🎭 Role', u['role'].title()), ('📦 Product', product), ('⏳ Subscription', duration),
        ('🔢 Quantity', qty), ('💵 Price', lkr(price) + (' each' if qty > 1 else '')),
        ('💰 Total paid', lkr(total)), ('👛 Balance left', lkr(bal))], 'purple')
    return jsonify({'keys': out, 'total': total, 'balance': bal, 'price': price})

@app.route('/api/resellers', methods=['POST'])
def create_reseller():
    u, err = need_perm('resellers')
    if err:
        return err
    d = body()
    name = (d.get('name') or '').strip()
    pw = d.get('pass') or ''
    coins = max(0.0, money(d.get('coins') or 0))
    if not name or not pw:
        return jsonify({'error': 'Enter username and password.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'Username already exists.'}), 400
        c.execute('INSERT INTO users(name, pass, role, coins, plain) VALUES(?,?,?,?,?)',
                  (name, generate_password_hash(pw), 'reseller', coins, pw))
        if coins > 0:
            record_tx(c, name, 'topup', coins, u['name'], note='Starting balance')
        c.commit()
    discord_send('orders', '🆕 Reseller login created', [('👤 Username', name), ('👛 Starting balance', lkr(coins)), ('🛡️ By', u['name'])], 'blue')
    return jsonify({'ok': True})

@app.route('/api/resellers/<path:name>', methods=['DELETE'])
def delete_reseller(name):
    u, err = need_perm('resellers')
    if err:
        return err
    with tx() as c:
        if not c.execute("SELECT 1 FROM users WHERE name = ? AND role = 'reseller'", (name,)).fetchone():
            return jsonify({'error': 'Reseller not found.'}), 404
        c.execute('DELETE FROM users WHERE name = ?', (name,))
        c.execute('DELETE FROM prices WHERE reseller = ?', (name,))
        c.execute('DELETE FROM assigned WHERE owner = ?', (name,))
        c.execute('DELETE FROM sessions WHERE name = ?', (name,))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/prices', methods=['POST'])
def set_price():
    u, err = need_perm('prices')
    if err:
        return err
    d = body()
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid price.'}), 400
    if amount < 0:
        return jsonify({'error': 'Enter a valid price.'}), 400
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and duration.'}), 400
        if not c.execute("SELECT 1 FROM users WHERE name = ? AND role = 'reseller'", (d.get('reseller'),)).fetchone():
            return jsonify({'error': 'Select a reseller.'}), 400
        c.execute('INSERT OR REPLACE INTO prices VALUES(?,?,?,?)', (d['reseller'], d['product'], d['duration'], amount))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/coins', methods=['POST'])
def change_coins():
    u, err = need_perm('balance')
    if err:
        return err
    d = body()
    try:
        amount = money(d.get('amount'))
    except (TypeError, ValueError):
        amount = 0.0
    if amount <= 0:
        return jsonify({'error': 'Select an account and enter a valid amount.'}), 400
    mode = d.get('mode')
    note = (d.get('note') or '').strip()[:120]
    with tx() as c:
        r = c.execute('SELECT * FROM users WHERE name = ?', (d.get('reseller'),)).fetchone()
        if not r:
            return jsonify({'error': 'Select an account and enter a valid amount.'}), 400
        if mode == 'remove' and money(r['coins']) < amount:
            return jsonify({'error': 'Insufficient balance.'}), 400
        delta = amount if mode == 'add' else -amount
        c.execute('UPDATE users SET coins = coins + ? WHERE name = ?', (delta, r['name']))
        record_tx(c, r['name'], 'topup' if mode == 'add' else 'deduct', delta, u['name'], note=note)
        c.commit()
        newbal = money(c.execute('SELECT coins FROM users WHERE name=?', (r['name'],)).fetchone()['coins'])
    discord_send('orders', ('💰 Balance added by admin' if mode == 'add' else '➖ Balance removed by admin'), [
        ('👤 Account', r['name']), ('💵 Amount', lkr(amount)), ('🛡️ By', u['name']),
        ('👛 New balance', lkr(newbal)), ('📝 Note', note or '-')], 'green' if mode == 'add' else 'red')
    return jsonify({'ok': True})

@app.route('/api/products', methods=['POST'])
def add_product():
    u, err = need_perm('products')
    if err:
        return err
    name = (body().get('name') or '').strip()[:60]
    if not name:
        return jsonify({'error': 'Type a product name.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM products WHERE lower(name) = lower(?)', (name,)).fetchone():
            return jsonify({'error': 'This product already exists.'}), 400
        pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM products').fetchone()['p']
        c.execute('INSERT INTO products VALUES(?,?)', (name, pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/products/<path:old>', methods=['PUT', 'DELETE'])
def product_one(old):
    u, err = need_perm('products')
    if err:
        return err
    with tx() as c:
        if not c.execute('SELECT 1 FROM products WHERE name = ?', (old,)).fetchone():
            return jsonify({'error': 'Product not found.'}), 404
        if request.method == 'DELETE':
            c.execute('DELETE FROM inventory WHERE product = ?', (old,))
            c.execute('DELETE FROM prices WHERE product = ?', (old,))
            c.execute('DELETE FROM product_prices WHERE product = ?', (old,))
            c.execute('DELETE FROM products WHERE name = ?', (old,))
        else:
            new = (body().get('name') or '').strip()[:60]
            if not new:
                return jsonify({'error': 'Type a product name.'}), 400
            if new != old and c.execute('SELECT 1 FROM products WHERE lower(name) = lower(?)', (new,)).fetchone():
                return jsonify({'error': 'This product already exists.'}), 400
            c.execute('UPDATE products SET name = ? WHERE name = ?', (new, old))
            c.execute('UPDATE inventory SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE assigned SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE prices SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE product_prices SET product = ? WHERE product = ?', (new, old))
            c.execute('UPDATE transactions SET product = ? WHERE product = ?', (new, old))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/durations', methods=['POST'])
def add_duration():
    u, err = need('admin')
    if err:
        return err
    d = body()
    try:
        label, amt = build_label(d.get('amount') or 1, d.get('unit'))
        price = max(0.0, money(d.get('price') or 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid time and price.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
            return jsonify({'error': 'This duration already exists.'}), 400
        pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM durations').fetchone()['p']
        c.execute('INSERT INTO durations VALUES(?,?,?,?,?)', (label, amt, d['unit'], price, pos))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/durations/<path:old>', methods=['PUT', 'DELETE'])
def duration_one(old):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        if not c.execute('SELECT 1 FROM durations WHERE label = ?', (old,)).fetchone():
            return jsonify({'error': 'Duration not found.'}), 404
        if request.method == 'DELETE':
            if c.execute('SELECT 1 FROM inventory WHERE duration = ?', (old,)).fetchone():
                return jsonify({'error': "Remove this duration's keys from stock first."}), 400
            c.execute('DELETE FROM prices WHERE duration = ?', (old,))
            c.execute('DELETE FROM product_prices WHERE duration = ?', (old,))
            c.execute('DELETE FROM durations WHERE label = ?', (old,))
        else:
            d = body()
            try:
                label, amt = build_label(d.get('amount') or 1, d.get('unit'))
                price = max(0.0, money(d.get('price') or 0))
            except (TypeError, ValueError):
                return jsonify({'error': 'Enter a valid time and price.'}), 400
            if label != old and c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
                return jsonify({'error': 'This duration already exists.'}), 400
            c.execute('UPDATE durations SET label=?, amount=?, unit=?, price=? WHERE label = ?',
                      (label, amt, d['unit'], price, old))
            if label != old:
                c.execute('UPDATE inventory SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE assigned SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE prices SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE product_prices SET duration = ? WHERE duration = ?', (label, old))
                c.execute('UPDATE transactions SET duration = ? WHERE duration = ?', (label, old))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/account', methods=['POST'])
def change_account():
    u, err = need('admin')
    if err:
        return err
    d = body()
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if not check_password_hash(me['pass'], d.get('currentPass') or ''):
            return jsonify({'error': 'Current password is wrong.'}), 400
        new_name = (d.get('newName') or '').strip() or me['name']
        if len(new_name) > 60:
            return jsonify({'error': 'Username is too long.'}), 400
        if new_name.lower() != me['name'].lower() and \
                c.execute('SELECT 1 FROM users WHERE lower(name) = lower(?)', (new_name,)).fetchone():
            return jsonify({'error': 'That username is taken.'}), 400
        new_pass = d.get('newPass') or ''
        if new_pass and len(new_pass) < 6:
            return jsonify({'error': 'New password must be at least 6 characters.'}), 400
        pw_hash = generate_password_hash(new_pass) if new_pass else me['pass']
        c.execute('UPDATE users SET name = ?, pass = ? WHERE name = ?', (new_name, pw_hash, me['name']))
        c.execute('UPDATE sessions SET name = ? WHERE name = ?', (new_name, me['name']))
        c.commit()
    return jsonify({'ok': True, 'name': new_name})


@app.route('/api/product-subs', methods=['POST'])
def product_sub_add():
    u, err = need_perm('subs')
    if err:
        return err
    d = body()
    if d.get('price') in (None, ''):
        return jsonify({'error': 'Enter a price.'}), 400
    try:
        label, amt = build_label(d.get('amount') or 1, d.get('unit'))
        price = money(d.get('price'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid time and price.'}), 400
    if price < 0:
        return jsonify({'error': 'Enter a valid price.'}), 400
    with tx() as c:
        if not c.execute('SELECT 1 FROM products WHERE name = ?', (d.get('product'),)).fetchone():
            return jsonify({'error': 'Choose a product first.'}), 400
        if not c.execute('SELECT 1 FROM durations WHERE label = ?', (label,)).fetchone():
            pos = c.execute('SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM durations').fetchone()['p']
            c.execute('INSERT INTO durations VALUES(?,?,?,?,?)', (label, amt, d['unit'], 0, pos))
        c.execute('INSERT OR REPLACE INTO product_prices VALUES(?,?,?)', (d['product'], label, price))
        c.commit()
    return jsonify({'ok': True, 'label': label})

@app.route('/api/product-prices', methods=['POST', 'DELETE'])
def product_price():
    u, err = need_perm('subs')
    if err:
        return err
    d = body()
    with tx() as c:
        if not valid_pair(c, d.get('product'), d.get('duration')):
            return jsonify({'error': 'Choose a valid product and subscription.'}), 400
        if request.method == 'DELETE':
            if c.execute('SELECT 1 FROM inventory WHERE product=? AND duration=?', (d['product'], d['duration'])).fetchone():
                return jsonify({'error': "Remove this subscription's keys from stock first."}), 400
            c.execute('DELETE FROM product_prices WHERE product=? AND duration=?', (d['product'], d['duration']))
            c.execute('DELETE FROM prices WHERE product=? AND duration=?', (d['product'], d['duration']))
            if not c.execute('SELECT 1 FROM product_prices WHERE duration=?', (d['duration'],)).fetchone() and \
               not c.execute('SELECT 1 FROM inventory WHERE duration=?', (d['duration'],)).fetchone():
                c.execute('DELETE FROM durations WHERE label=?', (d['duration'],))
        else:
            try:
                price = money(d.get('price'))
            except (TypeError, ValueError):
                return jsonify({'error': 'Enter a valid price.'}), 400
            if price < 0 or d.get('price') in (None, ''):
                return jsonify({'error': 'Enter a valid price.'}), 400
            c.execute('INSERT OR REPLACE INTO product_prices VALUES(?,?,?)', (d['product'], d['duration'], price))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/password', methods=['POST'])
def change_password():
    u, err = need()
    if err:
        return err
    d = body()
    new_pass = d.get('newPass') or ''
    if len(new_pass) < 6:
        return jsonify({'error': 'New password must be at least 6 characters.'}), 400
    with tx() as c:
        me = c.execute('SELECT * FROM users WHERE name = ?', (u['name'],)).fetchone()
        if not check_password_hash(me['pass'], d.get('currentPass') or ''):
            return jsonify({'error': 'Current password is wrong.'}), 400
        c.execute('UPDATE users SET pass = ?, plain = ? WHERE name = ?',
                  (generate_password_hash(new_pass), new_pass, me['name']))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/admin/financial-perms', methods=['POST'])
def save_financial_perms():
    u, err = need('admin')
    if err:
        return err
    d = body()
    perms = {k: bool(d.get(k)) for k in PERM_KEYS}
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('financial_perms',?)", (json.dumps(perms),))
        c.commit()
    return jsonify({'ok': True, 'perms': perms})

@app.route('/api/admins', methods=['POST'])
def create_admin_user():
    u, err = need('admin')
    if err:
        return err
    d = body()
    name = (d.get('name') or '').strip()[:60]
    password = d.get('pass') or ''
    if not name or len(password) < 6:
        return jsonify({'error': 'Enter a username and a password of at least 6 characters.'}), 400
    with tx() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(name)=lower(?)', (name,)).fetchone():
            return jsonify({'error': 'That username already exists.'}), 400
        c.execute('INSERT INTO users(name,pass,role,coins,plain) VALUES(?,?,?,?,?)',
                  (name, generate_password_hash(password), 'financial' if str(d.get('role') or '') == 'financial' else 'admin', 0, ''))
        c.commit()
    return jsonify({'ok': True, 'name': name})

@app.route('/api/admin/settings', methods=['POST'])
def save_portal_settings():
    u, err = need('admin')
    if err:
        return err
    d = body()
    instructions = (d.get('paymentInstructions') or '').strip()[:2000]
    email = (d.get('supportEmail') or '').strip()[:254]
    if email and ('@' not in email or ' ' in email):
        return jsonify({'error': 'Enter a valid support email address.'}), 400
    with tx() as c:
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', ('payment_instructions', instructions))
        c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', ('support_email', email))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/topups', methods=['POST'])
def submit_topup():
    u, err = need()
    if err:
        return err
    if u['role'] != 'reseller':
        return jsonify({'error': 'Only reseller accounts can request wallet top-ups.'}), 403
    try:
        amount = money(request.form.get('amount'))
    except (TypeError, ValueError):
        amount = 0
    method = (request.form.get('method') or '').strip()[:60]
    reference = (request.form.get('reference') or '').strip()[:120]
    proof = request.files.get('proof')
    if amount <= 0 or not method or not proof:
        return jsonify({'error': 'Enter an amount, payment method and screenshot.'}), 400
    if not proof.mimetype.startswith('image/'):
        return jsonify({'error': 'Payment proof must be an image.'}), 400
    data = proof.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        return jsonify({'error': 'Screenshot must be 5 MB or smaller.'}), 400
    with tx() as c:
        rid = uuid.uuid4().hex
        c.execute('INSERT INTO topup_requests(id,user,amount,method,reference,status,created,screenshot,screenshot_name,screenshot_type) VALUES(?,?,?,?,?,?,?,?,?,?)',
                  (rid, u['name'], amount, method, reference, 'pending', sl_stamp(),
                   sqlite3.Binary(data), os.path.basename(proof.filename or 'proof'), proof.mimetype))
        c.commit()
    discord_send('orders', '💳 New top-up request — waiting for admin', [
        ('👤 User', u['name']), ('💵 Amount to add', lkr(amount)), ('🏦 Method', method),
        ('🧾 Reference', reference or '-'), ('📌 Status', 'Pending approval')], 'amber')
    return jsonify({'ok': True, 'id': rid})

@app.route('/api/admin/topups/<rid>/proof')
def topup_proof(rid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        row = c.execute('SELECT screenshot,screenshot_name,screenshot_type FROM topup_requests WHERE id=?', (rid,)).fetchone()
    if not row or not row['screenshot']:
        return jsonify({'error': 'Payment proof not found.'}), 404
    return Response(row['screenshot'], mimetype=row['screenshot_type'] or 'application/octet-stream',
                    headers={'Content-Disposition': 'inline; filename="' + (row['screenshot_name'] or 'proof').replace('"','') + '"', 'X-Content-Type-Options': 'nosniff'})

@app.route('/api/admin/topups/<rid>/approve', methods=['POST'])
def approve_topup(rid):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        row = c.execute('SELECT * FROM topup_requests WHERE id=?', (rid,)).fetchone()
        if not row:
            return jsonify({'error': 'Request not found.'}), 404
        if row['status'] != 'pending':
            return jsonify({'error': 'This request has already been reviewed.'}), 409
        user = c.execute('SELECT name FROM users WHERE name=? AND role=\'reseller\'', (row['user'],)).fetchone()
        if not user:
            return jsonify({'error': 'Reseller account no longer exists.'}), 404
        c.execute('UPDATE users SET coins=coins+? WHERE name=?', (row['amount'], row['user']))
        c.execute("UPDATE topup_requests SET status='approved',reviewed_by=?,reviewed_at=?,admin_note='Wallet credited' WHERE id=?",
                  (u['name'], sl_stamp(), rid))
        record_tx(c, row['user'], 'topup', row['amount'], u['name'], note='Approved wallet top-up · ' + row['method'])
        c.commit()
        newbal = money(c.execute('SELECT coins FROM users WHERE name=?', (row['user'],)).fetchone()['coins'])
    discord_send('orders', '✅ Top-up approved', [
        ('👤 User', row['user']), ('💵 Amount added', lkr(row['amount'])), ('🏦 Method', row['method']),
        ('🛡️ Approved by', u['name']), ('👛 New balance', lkr(newbal))], 'green')
    return jsonify({'ok': True})

@app.route('/api/admin/topups/<rid>/reject', methods=['POST'])
def reject_topup(rid):
    u, err = need('admin')
    if err:
        return err
    note = (body().get('note') or 'Payment could not be verified.').strip()[:300]
    with tx() as c:
        row = c.execute('SELECT status,user,amount,method FROM topup_requests WHERE id=?', (rid,)).fetchone()
        if not row:
            return jsonify({'error': 'Request not found.'}), 404
        if row['status'] != 'pending':
            return jsonify({'error': 'This request has already been reviewed.'}), 409
        c.execute("UPDATE topup_requests SET status='rejected',reviewed_by=?,reviewed_at=?,admin_note=? WHERE id=?",
                  (u['name'], sl_stamp(), note, rid))
        c.commit()
    discord_send('orders', '❌ Top-up rejected', [
        ('👤 User', row['user']), ('💵 Amount', lkr(row['amount'])), ('🏦 Method', row['method']),
        ('🛡️ Rejected by', u['name']), ('📝 Reason', note)], 'red')
    return jsonify({'ok': True})

@app.route('/api/support', methods=['POST'])
def create_support_ticket():
    u, err = need()
    if err:
        return err
    if u['role'] != 'reseller':
        return jsonify({'error': 'Only reseller accounts can open support tickets.'}), 403
    d = body()
    subject = (d.get('subject') or '').strip()[:100]
    message = (d.get('message') or '').strip()[:3000]
    category = (d.get('category') or 'Other').strip()[:60]
    if not subject or not message:
        return jsonify({'error': 'Enter a subject and message.'}), 400
    now = sl_stamp()
    with tx() as c:
        tid = uuid.uuid4().hex
        c.execute('INSERT INTO support_tickets VALUES(?,?,?,?,?,?,?)', (tid, u['name'], subject, category, 'open', now, now))
        c.execute('INSERT INTO support_messages VALUES(?,?,?,?,?,?)', (uuid.uuid4().hex, tid, u['name'], 'reseller', message, now))
        c.commit()
    discord_send('orders', '🎫 New support ticket', [('👤 User', u['name']), ('📂 Category', category),
                                                     ('📝 Subject', subject), ('💬 Message', message[:300])], 'blue')
    return jsonify({'ok': True, 'id': tid})

@app.route('/api/support/<tid>/reply', methods=['POST'])
def reply_support_ticket(tid):
    u, err = need()
    if err:
        return err
    message = (body().get('message') or '').strip()[:3000]
    if not message:
        return jsonify({'error': 'Type a message.'}), 400
    now = sl_stamp()
    with tx() as c:
        ticket = c.execute('SELECT * FROM support_tickets WHERE id=?', (tid,)).fetchone()
        if not ticket:
            return jsonify({'error': 'Support request not found.'}), 404
        if u['role'] != 'admin' and ticket['user'] != u['name']:
            return jsonify({'error': 'Not allowed.'}), 403
        role = 'admin' if u['role'] == 'admin' else 'reseller'
        status = 'answered' if role == 'admin' else 'open'
        c.execute('INSERT INTO support_messages VALUES(?,?,?,?,?,?)', (uuid.uuid4().hex, tid, u['name'], role, message, now))
        c.execute('UPDATE support_tickets SET status=?,updated=? WHERE id=?', (status, now, tid))
        c.commit()
    if role == 'reseller':
        discord_send('orders', '💬 Support reply from reseller', [('👤 User', u['name']), ('📝 Subject', ticket['subject']),
                                                                  ('💬 Message', message[:300])], 'blue')
    return jsonify({'ok': True})

@app.route('/api/admin/downloads', methods=['POST'])
def add_download():
    u, err = need('admin')
    if err:
        return err
    title = (request.form.get('title') or '').strip()[:120]
    product = (request.form.get('product') or '').strip()[:80]
    url = (request.form.get('url') or '').strip()[:1000]
    upload = request.files.get('file')
    if not product:
        return jsonify({'error': 'Enter the product name.'}), 400
    if not title:
        return jsonify({'error': 'Enter a download title.'}), 400
    if url and not url.lower().startswith(('https://','http://')):
        return jsonify({'error': 'Download links must start with http:// or https://.'}), 400
    data = None
    filename = None
    mimetype = None
    if upload:
        data = upload.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            return jsonify({'error': 'File must be 8 MB or smaller.'}), 400
        filename = os.path.basename(upload.filename or 'download.bin')[:200]
        mimetype = upload.mimetype or 'application/octet-stream'
    if not url and not data:
        return jsonify({'error': 'Add an external link or upload a file.'}), 400
    with tx() as c:
        c.execute('INSERT INTO downloads VALUES(?,?,?,?,?,?,?,?)',
                  (uuid.uuid4().hex, title, product, url, sqlite3.Binary(data) if data is not None else None,
                   filename, mimetype, sl_stamp()))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/downloads/<did>/file')
def download_file(did):
    u, err = need()
    if err:
        return err
    with tx() as c:
        row = c.execute('SELECT file_data,file_name,file_type FROM downloads WHERE id=?', (did,)).fetchone()
    if not row or not row['file_data']:
        return jsonify({'error': 'File not found.'}), 404
    filename = (row['file_name'] or 'download').replace('"','')
    return Response(row['file_data'], mimetype=row['file_type'] or 'application/octet-stream',
                    headers={'Content-Disposition': 'attachment; filename="' + filename + '"', 'X-Content-Type-Options': 'nosniff'})

@app.route('/api/admin/downloads/<did>', methods=['DELETE'])
def delete_download(did):
    u, err = need('admin')
    if err:
        return err
    with tx() as c:
        c.execute('DELETE FROM downloads WHERE id=?', (did,))
        c.commit()
    return jsonify({'ok': True})

BACKUP_TABLES = ['users', 'products', 'durations', 'product_prices', 'prices', 'inventory', 'assigned', 'transactions', 'settings', 'topup_requests', 'support_tickets', 'support_messages', 'downloads']

@app.route('/api/admin/backup')
def make_backup():
    u, err = need('admin')
    if err:
        return err
    data = {'app': 'ShadowXcheatZz dashboard', 'version': 2, 'created': datetime.now().isoformat(timespec='seconds')}
    with tx() as c:
        for t in BACKUP_TABLES:
            rows = []
            for row in c.execute(f'SELECT * FROM {t}'):
                item = dict(row)
                for field in ('screenshot', 'file_data'):
                    if isinstance(item.get(field), (bytes, bytearray)):
                        item[field] = base64.b64encode(item[field]).decode('ascii')
                        item[field + '_base64'] = True
                rows.append(item)
            data[t] = rows
    fname = 'ShadowX-backup-' + now_sl().strftime('%Y%m%d-%H%M') + '.json'
    return Response(json.dumps(data, indent=1), mimetype='application/json',
                    headers={'Content-Disposition': f'attachment; filename="{fname}"'})

@app.route('/api/admin/restore', methods=['POST'])
def restore_backup():
    u, err = need('admin')
    if err:
        return err
    data = body()
    if data.get('app') != 'ShadowXcheatZz dashboard':
        return jsonify({'error': 'This file is not a dashboard backup.'}), 400
    counts = {}
    with tx() as c:
        n = 0
        for r in data.get('users', []):
            if r.get('role') not in ('admin', 'reseller') or not r.get('name') or not r.get('pass'):
                continue
            if r.get('role') == 'admin' and r.get('name') == u['name']:
                c.execute('UPDATE users SET coins = ? WHERE name = ?', (money(r.get('coins')), u['name']))
                counts['admin wallet'] = 1
                continue
            c.execute('INSERT OR REPLACE INTO users(name, pass, role, coins, plain) VALUES(?,?,?,?,?)',
                      (r['name'], r['pass'], r['role'], money(r.get('coins')), r.get('plain') or ''))
            n += 1
        counts['accounts'] = n
        restore_columns = {
            'products': ['name','pos'], 'durations': ['label','amount','unit','price','pos'],
            'product_prices': ['product','duration','price'], 'prices': ['reseller','product','duration','amount'],
            'inventory': ['id','product','duration','key'], 'assigned': ['id','product','duration','key','owner','date'],
            'transactions': ['id','time','user','kind','amount','product','duration','qty','by','keys','balance','note'],
            'settings': ['key','value'],
            'topup_requests': ['id','user','amount','method','reference','status','created','screenshot','screenshot_name','screenshot_type','reviewed_by','reviewed_at','admin_note'],
            'support_tickets': ['id','user','subject','category','status','created','updated'],
            'support_messages': ['id','ticket_id','sender','role','message','created'],
            'downloads': ['id','title','product','url','file_data','file_name','file_type','created']
        }
        for t in ['products', 'durations', 'product_prices', 'prices']:
            rows = data.get(t, [])
            for item in rows:
                cols = [k for k in restore_columns[t] if k in item]
                if not cols: continue
                c.execute(f"INSERT OR REPLACE INTO {t}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                          tuple(item.get(k) for k in cols))
            counts[t] = len(rows)
        for t in ['inventory', 'assigned', 'transactions']:
            rows = data.get(t, [])
            for item in rows:
                cols = [k for k in restore_columns[t] if k in item]
                if not cols: continue
                c.execute(f"INSERT OR IGNORE INTO {t}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                          tuple(item.get(k) for k in cols))
            counts[t] = len(rows)
        for t in ['settings', 'topup_requests', 'support_tickets', 'support_messages', 'downloads']:
            rows = data.get(t, [])
            for raw in rows:
                item = dict(raw)
                for field in ('screenshot', 'file_data'):
                    if item.pop(field + '_base64', False) and item.get(field):
                        try: item[field] = sqlite3.Binary(base64.b64decode(item[field], validate=True))
                        except Exception: item[field] = None
                cols = [k for k in restore_columns[t] if k in item]
                if not cols: continue
                c.execute(f"INSERT OR REPLACE INTO {t}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                          tuple(item.get(k) for k in cols))
            counts[t] = len(rows)
        c.commit()
    return jsonify({'ok': True, 'counts': counts})


@app.route('/api/admin/discord', methods=['POST'])
def save_discord():
    u, err = need('admin')
    if err:
        return err
    d = body()
    clean = {}
    for kind in HOOK_KEYS:
        url = (d.get(kind) or '').strip()
        if url and not HOOK_RE.match(url):
            label = 'Payments & orders' if kind == 'orders' else 'Online activity'
            return jsonify({'error': label + ' link must be a Discord webhook URL (https://discord.com/api/webhooks/...).'}), 400
        clean[kind] = url
    with tx() as c:
        for kind, url in clean.items():
            c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)', (HOOK_KEYS[kind], url))
        c.commit()
    return jsonify({'ok': True})

@app.route('/api/admin/discord/test', methods=['POST'])
def test_discord():
    u, err = need('admin')
    if err:
        return err
    kind = body().get('kind')
    if kind not in HOOK_KEYS:
        return jsonify({'error': 'Unknown webhook.'}), 400
    title = '✅ Test — payments & orders hook works' if kind == 'orders' else '✅ Test — online activity hook works'
    ok, msg = discord_send(kind, title, [('🛡️ Sent by', u['name']), ('ℹ️ Info', 'Save the link first, then test.')], 'green', sync=True)
    return jsonify({'ok': ok, 'message': msg}), (200 if ok else 400)

@app.route('/api/admin/analytics')
def analytics():
    u, err = need('admin')
    if err:
        return err
    try:
        days = int(request.args.get('days', 30))
    except ValueError:
        days = 30
    days = days if days in (1, 7, 30, 90) else 30
    today = now_sl().date()
    start = today - timedelta(days=days - 1)
    start_s = start.strftime('%Y-%m-%d')
    out = {'days': days, 'start': start_s}
    with tx() as c:
        tx_rows = c.execute('SELECT time,user,kind,amount,product,duration,qty,by,note FROM transactions '
                            'WHERE substr(time,1,10) >= ? ORDER BY rowid', (start_s,)).fetchall()
        series = {}
        for i in range(days):
            dstr = (start + timedelta(days=i)).strftime('%Y-%m-%d')
            series[dstr] = {'date': dstr, 'revenue': 0.0, 'keys': 0, 'orders': 0, 'topups': 0.0}
        prod, res, hours = {}, {}, [0] * 24
        rev = keys = orders = approved = manual = removed = 0.0
        for t in tx_rows:
            day = (t['time'] or '')[:10]
            row = series.get(day)
            if t['kind'] == 'purchase':
                amt = -float(t['amount'] or 0)
                q = int(t['qty'] or 0)
                rev += amt; keys += q; orders += 1
                if row:
                    row['revenue'] += amt; row['keys'] += q; row['orders'] += 1
                p = prod.setdefault(t['product'] or '-', {'name': t['product'] or '-', 'revenue': 0.0, 'keys': 0})
                p['revenue'] += amt; p['keys'] += q
                r = res.setdefault(t['user'], {'name': t['user'], 'revenue': 0.0, 'keys': 0, 'orders': 0})
                r['revenue'] += amt; r['keys'] += q; r['orders'] += 1
                try:
                    hours[int((t['time'] or '')[11:13])] += 1
                except ValueError:
                    pass
            elif t['kind'] == 'topup':
                amt = float(t['amount'] or 0)
                if (t['note'] or '').startswith('Approved wallet top-up'):
                    approved += amt
                else:
                    manual += amt
                if row:
                    row['topups'] += amt
            elif t['kind'] == 'deduct':
                removed += -float(t['amount'] or 0)
        topups = c.execute('SELECT user,amount,method,status,created FROM topup_requests '
                           'WHERE substr(created,1,10) >= ?', (start_s,)).fetchall()
        methods = {}
        for r in topups:
            if r['status'] == 'approved':
                m = methods.setdefault(r['method'] or 'Other', {'name': r['method'] or 'Other', 'amount': 0.0, 'count': 0})
                m['amount'] += float(r['amount'] or 0); m['count'] += 1
        pend = c.execute("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM topup_requests WHERE status='pending'").fetchone()
        act = c.execute('SELECT time,user,role,event,detail FROM activity WHERE substr(time,1,10) >= ? ORDER BY id DESC LIMIT 400',
                        (start_s,)).fetchall()
        logins = [a for a in act if a['event'] == 'login']
        feed = []
        for a in act[:30]:
            feed.append({'time': a['time'], 'user': a['user'], 'kind': a['event'], 'text': a['detail'] or ''})
        for t in c.execute('SELECT time,user,kind,amount,product,duration,qty,note FROM transactions ORDER BY rowid DESC LIMIT 30'):
            text = ''
            if t['kind'] == 'purchase':
                text = '%s · %s × %s' % (t['product'], t['duration'], t['qty'])
            else:
                text = t['note'] or ''
            feed.append({'time': t['time'], 'user': t['user'], 'kind': t['kind'], 'amount': float(t['amount'] or 0), 'text': text})
        feed.sort(key=lambda x: x['time'] or '', reverse=True)
        stock = [dict(r) for r in c.execute('SELECT product, duration, COUNT(*) AS count FROM inventory GROUP BY product, duration ORDER BY count')]
        liability = c.execute("SELECT COALESCE(SUM(coins),0) s, COUNT(*) n FROM users WHERE role='reseller'").fetchone()
        stock_total = c.execute('SELECT COUNT(*) n FROM inventory').fetchone()['n']
        sold_total = c.execute('SELECT COUNT(*) n FROM assigned').fetchone()['n']
    now = time.time()
    online = sorted([n for n, ts in LAST_SEEN.items() if now - ts <= ONLINE_SECONDS])
    out.update({
        'totals': {'revenue': rev, 'keys': int(keys), 'orders': int(orders), 'topupApproved': approved, 'topupManual': manual,
                   'removed': removed, 'logins': len(logins), 'activeUsers': len({a['user'] for a in logins}),
                   'pendingCount': pend['n'], 'pendingAmount': float(pend['s']), 'walletTotal': float(liability['s']),
                   'resellers': liability['n'], 'stockLeft': stock_total, 'keysSoldAllTime': sold_total},
        'series': list(series.values()),
        'products': sorted(prod.values(), key=lambda x: -x['revenue'])[:6],
        'resellers': sorted(res.values(), key=lambda x: -x['revenue'])[:6],
        'methods': sorted(methods.values(), key=lambda x: -x['amount']),
        'hours': hours, 'online': online, 'lowStock': [x for x in stock if x['count'] <= 3][:8],
        'feed': feed[:25]})
    return jsonify(out)

if __name__ == '__main__':
    app.run(debug=True, port=5000)
