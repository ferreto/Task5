import random


CURSOR_SCRIPT = r"""
(() => {
  const INSTALL = () => {
    if (!document.documentElement) { setTimeout(INSTALL, 0); return; }
    if (document.getElementById('__pw_cursor_root')) return;

    const root = document.createElement('div');
    root.id = '__pw_cursor_root';
    root.style.cssText =
      'position:fixed;inset:0;pointer-events:none;z-index:2147483647;overflow:hidden;';
    document.documentElement.appendChild(root);

    const circle = document.createElement('div');
    circle.style.cssText =
      'position:fixed;width:64px;height:64px;border-radius:50%;' +
      'background:rgba(255,235,59,0.45);transform:translate(-50%,-50%);' +
      'left:-9999px;top:-9999px;pointer-events:none;';
    root.appendChild(circle);

    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('width', '32');
    svg.setAttribute('height', '32');
    svg.style.cssText =
      'position:fixed;left:-9999px;top:-9999px;pointer-events:none;' +
      'filter:drop-shadow(0 0 2px rgba(0,0,0,0.4));';
    const path = document.createElementNS(svgNS, 'path');
    path.setAttribute('d', 'M4,4 L4,26 L11,20 L15,29 L19,27 L15,18 L24,18 Z');
    path.setAttribute('fill', 'white');
    path.setAttribute('stroke', 'black');
    path.setAttribute('stroke-width', '2');
    path.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(path);
    root.appendChild(svg);

    window.__pw_cursor_move = (x, y) => {
      circle.style.left = x + 'px';
      circle.style.top  = y + 'px';
      svg.style.left = (x - 4) + 'px';
      svg.style.top  = (y - 4) + 'px';
    };

    window.__pw_cursor_ripple = (x, y) => {
      const r = document.createElement('div');
      r.style.cssText =
        'position:fixed;left:' + x + 'px;top:' + y + 'px;' +
        'width:10px;height:10px;border-radius:50%;' +
        'background:rgba(255,235,59,0.7);transform:translate(-50%,-50%);' +
        'pointer-events:none;' +
        'transition:width 0.5s ease-out,height 0.5s ease-out,opacity 0.5s ease-out;';
      root.appendChild(r);
      requestAnimationFrame(() => {
        r.style.width = '72px';
        r.style.height = '72px';
        r.style.opacity = '0';
      });
      setTimeout(() => r.remove(), 600);
    };

    window.__pw_cursor_callout = (text, bg, fg, fade) => {
      const box = document.createElement('div');
      box.style.cssText =
        'position:fixed;left:60px;bottom:60px;' +
        'background:' + bg + ';color:' + fg + ';' +
        'font-family:sans-serif;font-size:16pt;padding:10px 16px;' +
        'border-radius:8px;pointer-events:none;opacity:0;' +
        'transition:opacity ' + fade + 'ms ease-in-out;' +
        'box-shadow:0 2px 8px rgba(0,0,0,0.3);max-width:70vw;z-index:1;';
      box.textContent = text;
      root.appendChild(box);
      requestAnimationFrame(() => { box.style.opacity = '1'; });
      setTimeout(() => { box.style.opacity = '0'; }, fade + 2000);
      setTimeout(() => { box.remove(); }, fade * 2 + 2500);
    };

    document.addEventListener(
      'mousemove',
      (e) => window.__pw_cursor_move(e.clientX, e.clientY),
      true,
    );
    document.addEventListener(
      'mousedown',
      (e) => window.__pw_cursor_ripple(e.clientX, e.clientY),
      true,
    );
  };

  INSTALL();
})();
"""


def install_cursor(page):
    page.add_init_script(CURSOR_SCRIPT)


def smooth_move(page, from_xy, to_xy, duration_ms=700, steps=30):
    x1, y1 = from_xy
    x2, y2 = to_xy
    for i in range(1, steps + 1):
        t = i / steps
        e = t * t * (3 - 2 * t)
        page.mouse.move(x1 + (x2 - x1) * e, y1 + (y2 - y1) * e)
        page.wait_for_timeout(max(5, duration_ms // steps))
    return (x2, y2)


def human_type(page, text, min_delay=40, max_delay=130):
    for ch in text:
        page.keyboard.type(ch)
        page.wait_for_timeout(random.randint(min_delay, max_delay))


def restore_cursor(page, pos):
    try:
        page.evaluate(
            "([x, y]) => { if (window.__pw_cursor_move) "
            "window.__pw_cursor_move(x, y); }",
            [pos[0], pos[1]],
        )
    except Exception:
        pass
