# Tiny SVG helper for clean architecture diagrams.
from html import escape
FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
PAL = {
  'legacy': ('#FFF8E6', '#C98A00', '#7A5300'),
  'new':    ('#EEF4FB', '#2F6DB5', '#163E6B'),
  'core':   ('#FFFFFF', '#2F6DB5', '#163E6B'),
  'ext':    ('#F3EEFB', '#7B57C2', '#4A2F80'),
  'user':   ('#EAF7EF', '#2E8B57', '#1D5C39'),
  'danger': ('#FDEDEC', '#C0392B', '#8E2A20'),
  'muted':  ('#F4F6F8', '#8A97A5', '#3E4A57'),
}
class SVG:
    def __init__(s, w, h):
        s.w, s.h, s.parts = w, h, []
    def add(s, x): s.parts.append(x)
    def band(s, x, y, w, h, kind, title, subtitle=''):
        fill, stroke, ink = PAL[kind]
        s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{fill}" stroke="{stroke}" stroke-width="1.5" stroke-dasharray="{"6 5" if kind=="legacy" else "0"}"/>')
        s.add(f'<text x="{x+18}" y="{y+28}" font-size="15" font-weight="700" fill="{ink}" letter-spacing=".4">{escape(title)}</text>')
        if subtitle: s.add(f'<text x="{x+18}" y="{y+47}" font-size="12" fill="{ink}" opacity=".8">{escape(subtitle)}</text>')
    def box(s, x, y, w, h, kind, title, lines=(), num=None, icon=None, dashed=False, title_size=14):
        fill, stroke, ink = PAL[kind]
        s.add(f'<rect x="{x+2}" y="{y+3}" width="{w}" height="{h}" rx="10" fill="#0B1F33" opacity=".06"/>')
        s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{" stroke-dasharray=\"5 4\"" if dashed else ""}/>')
        s.add(f'<rect x="{x}" y="{y}" width="6" height="{h}" rx="3" fill="{stroke}"/>')
        tx = x + 18
        if num is not None:
            s.add(f'<circle cx="{x+w-18}" cy="{y+18}" r="11" fill="{stroke}"/><text x="{x+w-18}" y="{y+22.5}" font-size="12" font-weight="700" fill="#fff" text-anchor="middle">{num}</text>')
        s.add(f'<text x="{tx}" y="{y+24}" font-size="{title_size}" font-weight="700" fill="{ink}">{escape(title)}</text>')
        for i, ln in enumerate(lines):
            mono = ln.startswith('`') and ln.endswith('`') and ln.count('`') == 2
            t = ln.replace('`', '')
            s.add(f'<text x="{tx}" y="{y+44+i*16}" font-size="11.5" fill="#33414F"{" font-family=\"Consolas, Menlo, monospace\"" if mono else ""}>{escape(t)}</text>')
    def cyl(s, x, y, w, h, kind, title, lines=()):
        fill, stroke, ink = PAL[kind]
        e = 12
        s.add(f'<path d="M{x},{y+e} a{w/2},{e} 0 0,0 {w},0 v{h-2*e} a{w/2},{e} 0 0,1 {-w},0 z" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        s.add(f'<ellipse cx="{x+w/2}" cy="{y+e}" rx="{w/2}" ry="{e}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
        s.add(f'<text x="{x+w/2}" y="{y+e+28}" font-size="13.5" font-weight="700" fill="{ink}" text-anchor="middle">{escape(title)}</text>')
        for i, ln in enumerate(lines):
            s.add(f'<text x="{x+w/2}" y="{y+e+46+i*15}" font-size="11.2" fill="#33414F" text-anchor="middle">{escape(ln)}</text>')
    def arrow(s, pts, label='', color='#4A5A6A', dashed=False, lx=None, ly=None, width=1.8, anchor='middle'):
        d = 'M' + ' L'.join(f'{x},{y}' for x, y in pts)
        mid = 'arrB' if color == '#4A5A6A' else 'arr_' + color.strip('#')
        s.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{" stroke-dasharray=\"6 4\"" if dashed else ""} marker-end="url(#{mid})"/>')
        if color != '#4A5A6A' and mid not in s.__dict__.setdefault('markers', set()):
            s.markers.add(mid)
        if label:
            if lx is None:
                (x1, y1), (x2, y2) = pts[len(pts)//2 - 1], pts[len(pts)//2]
                lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 6
            for i, part in enumerate(label.split('\n')):
                s.add(f'<text x="{lx}" y="{ly + i*13}" font-size="11" fill="{color}" text-anchor="{anchor}" font-weight="600" paint-order="stroke" stroke="#ffffff" stroke-width="4">{escape(part)}</text>')
    def text(s, x, y, t, size=12, weight=400, color='#33414F', anchor='start'):
        s.add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(t)}</text>')
    def legend(s, x, y, items):
        for i, (kind, label) in enumerate(items):
            fill, stroke, _ = PAL[kind]
            s.add(f'<rect x="{x + i*175}" y="{y}" width="16" height="16" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
            s.add(f'<text x="{x + i*175 + 24}" y="{y+13}" font-size="12" fill="#33414F">{escape(label)}</text>')
    def render(s):
        markers = ''.join(f'<marker id="{m}" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#{m[4:]}"/></marker>' for m in getattr(s, 'markers', set()))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}" height="{s.h}" viewBox="0 0 {s.w} {s.h}" font-family="{FONT}">'
                f'<defs><marker id="arrB" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#4A5A6A"/></marker>{markers}</defs>'
                f'<rect width="100%" height="100%" fill="#FFFFFF"/>' + ''.join(s.parts) + '</svg>')
