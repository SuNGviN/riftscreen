# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Draws docs/architecture-<lang>.svg (the README diagram). python tools/make_diagram.py"""
from pathlib import Path
from xml.sax.saxutils import escape as e

T = {
    'en': dict(pc='Main PC · Windows', dev='Second device', drv='Virtual Display Driver', vd='virtual display · Win+P → Extend',
               app='RiftScreen', cap='capture', cmp='compress', send='send', net='Wi‑Fi / LAN',
               pic='picture', picsub='H.264 video · sharp JPEG tiles', inp='touch, mouse, keyboard', browser='any web browser',
               br2='Chrome · Edge · Safari', nothing='nothing to install', url='http://PC-IP:8765'),
    'ru': dict(pc='Основной ПК · Windows', dev='Второе устройство', drv='Virtual Display Driver', vd='виртуальный монитор · Win+P',
               app='RiftScreen', cap='захват', cmp='сжатие', send='отправка', net='Wi‑Fi / LAN',
               pic='изображение', picsub='видео H.264 · чёткие JPEG-плитки', inp='касания, мышь, клавиатура', browser='любой браузер',
               br2='Chrome · Edge · Safari', nothing='ничего ставить не нужно', url='http://IP-ПК:8765'),
}
FONT = "font-family=\"'Segoe UI', -apple-system, 'Helvetica Neue', Arial, sans-serif\""

def svg(t):
    W, H = 1080, 380
    L, R, CW = 28, 692, 360          # left card x, right card x, card width
    M = (L + CW + R) // 2            # middle of the gap
    def card(x, icon, title):
        return f"""
  <rect x="{x}" y="40" width="{CW}" height="300" rx="14" fill="url(#card)" stroke="url(#gold)" stroke-width="2"/>
  <path d="M{x} 84V54a14 14 0 0 1 14-14h{CW-28}a14 14 0 0 1 14 14v30z" fill="url(#red)"/>
  <line x1="{x}" y1="84" x2="{x+CW}" y2="84" stroke="#e2b54a" stroke-width="1.5"/>
  <g transform="translate({x+20} 50)">{icon}</g>
  <text x="{x+50}" y="68" font-size="17" font-weight="700" fill="#fbe7a6">{e(title)}</text>"""
    pc_icon = '<rect x="0" y="2" width="20" height="14" rx="2" fill="none" stroke="#f6dc7f" stroke-width="2"/><path d="M6 21h8M10 16v5" stroke="#f6dc7f" stroke-width="2"/>'
    tab_icon = '<rect x="2" y="0" width="16" height="22" rx="3" fill="none" stroke="#f6dc7f" stroke-width="2"/><path d="M8 18h4" stroke="#f6dc7f" stroke-width="2"/>'
    bx = [L + 24 + i * 108 for i in range(3)]
    tx = R + (CW - 220) // 2         # tablet x
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" {FONT}>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d130d"/><stop offset="1" stop-color="#120b07"/></linearGradient>
    <linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f8e08a"/><stop offset=".45" stop-color="#b8862e"/><stop offset=".7" stop-color="#f0cc62"/><stop offset="1" stop-color="#7a4c12"/></linearGradient>
    <linearGradient id="card" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2e1d12"/><stop offset="1" stop-color="#21140c"/></linearGradient>
    <linearGradient id="red" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a3150f"/><stop offset="1" stop-color="#6e0807"/></linearGradient>
    <linearGradient id="blue" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5b9bff"/><stop offset="1" stop-color="#2f5fc4"/></linearGradient>
    <linearGradient id="green" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4fd98d"/><stop offset="1" stop-color="#1f8f52"/></linearGradient>
    <marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#f0cc62"/></marker>
    <marker id="ahr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#e0574a"/></marker>
  </defs>
  <rect width="{W}" height="{H}" rx="16" fill="url(#bg)"/>
  <rect x="1.5" y="1.5" width="{W-3}" height="{H-3}" rx="15" fill="none" stroke="#5a3a1c" stroke-width="1.5"/>
{card(L, pc_icon, t['pc'])}
  <rect x="{L+24}" y="104" width="{CW-48}" height="72" rx="10" fill="#160d08" stroke="#6b4320"/>
  <text x="{L+42}" y="131" font-size="15" font-weight="700" fill="#f3e3bd">{e(t['drv'])}</text>
  <rect x="{L+42}" y="142" width="28" height="19" rx="3" fill="url(#blue)" stroke="#f0d27c" stroke-width="1.2"/>
  <rect x="{L+54}" y="148" width="28" height="19" rx="3" fill="url(#green)" stroke="#f0d27c" stroke-width="1.2"/>
  <text x="{L+94}" y="161" font-size="13.5" fill="#dcc59c">{e(t['vd'])}</text>
  <path d="M{L+CW//2} 178v24" stroke="#f0cc62" stroke-width="2" marker-end="url(#ah)"/>
  <rect x="{L+24}" y="208" width="{CW-48}" height="108" rx="10" fill="#160d08" stroke="#6b4320"/>
  <text x="{L+42}" y="236" font-size="15" font-weight="700" fill="#f3e3bd">{e(t['app'])}</text>
  <g font-size="13" font-weight="600" fill="#3a1d0c" text-anchor="middle">
    <rect x="{bx[0]+6}" y="254" width="84" height="40" rx="7" fill="#e2c9a3" stroke="#8a5a2a"/><text x="{bx[0]+48}" y="279">{e(t['cap'])}</text>
    <rect x="{bx[1]+6}" y="254" width="84" height="40" rx="7" fill="#e2c9a3" stroke="#8a5a2a"/><text x="{bx[1]+48}" y="279">{e(t['cmp'])}</text>
    <rect x="{bx[2]+6}" y="254" width="84" height="40" rx="7" fill="url(#red)" stroke="#e2b54a"/><text x="{bx[2]+48}" y="279" fill="#fbe2a0">{e(t['send'])}</text>
  </g>
  <path d="M{bx[0]+92} 274h18" stroke="#f0cc62" stroke-width="2" marker-end="url(#ah)"/>
  <path d="M{bx[1]+92} 274h18" stroke="#f0cc62" stroke-width="2" marker-end="url(#ah)"/>

  <g text-anchor="middle">
    <rect x="{M-58}" y="100" width="116" height="30" rx="15" fill="#160d08" stroke="url(#gold)" stroke-width="1.5"/>
    <text x="{M}" y="120" font-size="13.5" font-weight="700" fill="#f6dc7f">{e(t['net'])}</text>
    <text x="{M}" y="176" font-size="15" font-weight="700" fill="#f3e3bd">{e(t['pic'])}</text>
    <path d="M{L+CW+14} 192H{R-10}" stroke="#f0cc62" stroke-width="3" marker-end="url(#ah)"/>
    <text x="{M}" y="214" font-size="11.5" fill="#bfa47a">{e(t['picsub'])}</text>
    <text x="{M}" y="256" font-size="13.5" font-weight="700" fill="#f3e3bd">{e(t['inp'])}</text>
    <path d="M{R-14} 272H{L+CW+10}" stroke="#e0574a" stroke-width="3" marker-end="url(#ahr)"/>
  </g>
{card(R, tab_icon, t['dev'])}
  <rect x="{tx}" y="100" width="220" height="156" rx="14" fill="#0c0806" stroke="#8a6a3a" stroke-width="2"/>
  <rect x="{tx+12}" y="112" width="196" height="132" rx="5" fill="#1b2233"/>
  <rect x="{tx+12}" y="112" width="196" height="22" rx="5" fill="#2a3246"/>
  <rect x="{tx+20}" y="117" width="180" height="12" rx="6" fill="#141a28"/>
  <text x="{tx+26}" y="127" font-size="9.5" fill="#9fb3d9">{e(t['url'])}</text>
  <rect x="{tx+24}" y="142" width="78" height="54" rx="3" fill="#2c3448"/>
  <rect x="{tx+30}" y="150" width="50" height="5" rx="2.5" fill="#4a5672"/>
  <rect x="{tx+30}" y="160" width="62" height="5" rx="2.5" fill="#4a5672"/>
  <rect x="{tx+30}" y="170" width="40" height="5" rx="2.5" fill="#4a5672"/>
  <rect x="{tx+24}" y="202" width="78" height="34" rx="3" fill="#2c3448"/>
  <rect x="{tx+110}" y="142" width="88" height="94" rx="3" fill="url(#green)" opacity=".85"/>
  <path d="M{tx+144} 177l20 12-20 12z" fill="#eafff0"/>
  <g transform="translate({tx+50} 206)"><circle cx="12" cy="12" r="11" fill="none" stroke="#f6dc7f" stroke-width="1.6"/><circle cx="12" cy="12" r="4" fill="#f6dc7f"/></g>
  <g text-anchor="middle">
    <text x="{R+CW//2}" y="284" font-size="14" font-weight="700" fill="#f3e3bd">{e(t['browser'])} <tspan font-weight="400" fill="#dcc59c">· {e(t['br2'])}</tspan></text>
    <text x="{R+CW//2}" y="311" font-size="13" fill="#dcc59c"><tspan fill="#5be08c">●</tspan> {e(t['nothing'])}</text>
  </g>
</svg>
"""

if __name__ == '__main__':
    out = Path(__file__).resolve().parent.parent / 'docs'
    out.mkdir(exist_ok=True)
    for code, t in T.items():
        (out / f'architecture-{code}.svg').write_text(svg(t), 'utf-8')
    print('ok')
