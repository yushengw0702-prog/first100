// Offline Canvas stage. The same time in seconds drives choreography and sound.
const canvas = document.createElement("canvas");
canvas.width = 1080;
canvas.height = 1440;
const c = canvas.getContext("2d", { alpha: false });
const tau = 2 * Math.PI;
const clamp = (x) => Math.max(0, Math.min(1, x));
const ease = (x) => 1 - Math.pow(1 - clamp(x), 4);
const spring = (x) => 1 - Math.cos(10 * x) * Math.exp(-6 * x);
let project, images, ink, vivid, pale, pop;

async function setup(p) {
  project = p;
  images = await Promise.all(
    p.images.map(async (src) => {
      const image = new Image();
      image.src = src;
      await image.decode();
      return image;
    }),
  );
  const hue = Number.isFinite(p.hue) ? p.hue : 256;
  ink = `hsl(${hue},45%,12%)`;
  vivid = `hsl(${hue},85%,52%)`;
  pale = `hsl(${hue},98%,96%)`;
  pop = `hsl(${(hue + 155) % 360},100%,71%)`;
  // Maintain contrast on green and yellow brands.
  if (hue > 40 && hue < 193) vivid = `hsl(${hue},90%,29%)`;
}

function rect(x, y, w, h, r, color) {
  c.beginPath();
  c.roundRect(x, y, w, h, r);
  c.fillStyle = color;
  c.fill();
}
function local(x, y, angle, scale, fn) {
  c.save();
  c.translate(x, y);
  c.rotate(angle);
  c.scale(scale, scale);
  fn();
  c.restore();
}
function font(size, weight = 850) {
  c.font =
    weight +
    " " +
    size +
    'px "Helvetica Neue", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif';
  c.textBaseline = "middle";
}
function line(
  text,
  x,
  y,
  size,
  color,
  width = 920,
  align = "center",
  weight = 850,
) {
  font(size, weight);
  font(
    Math.min(size, (size * width) / Math.max(c.measureText(text).width, 1)),
    weight,
  );
  c.textAlign = align;
  c.fillStyle = color;
  c.fillText(text, x, y);
}
function headline(text, x, y, size, color, t, width = 950) {
  font(size);
  let rows = [text];
  if (c.measureText(text).width > width * 1.15) {
    const tokens = text.match(/[a-zA-Z0-9]+(?:[×.\-'][a-zA-Z0-9]+)*|./gu) || [];
    let best = Infinity;
    for (let i = 1; i < tokens.length; i++) {
      const pair = [
        tokens.slice(0, i).join("").trim(),
        tokens.slice(i).join("").trim(),
      ];
      if (!pair[0] || !pair[1] || /^[，。？！、,.?!]/.test(pair[1])) continue;
      const cost =
        Math.max(...pair.map((r) => c.measureText(r).width)) *
        (/[，。？！、,.?!]$/.test(pair[0]) ? 0.72 : 1);
      if (cost < best) {
        rows = pair;
        best = cost;
      }
    }
  }
  size = Math.min(
    size,
    ...rows.map((r) => (size * width) / Math.max(1, c.measureText(r).width)),
  );
  rows.forEach((row, i) => {
    const a = ease((t + 0.09 - i * 0.075) / 0.43);
    c.save();
    c.globalAlpha *= a;
    line(
      row,
      x,
      y + (i - (rows.length - 1) / 2) * size * 1.08 + (1 - a) * 105,
      size,
      color,
      width,
    );
    c.restore();
  });
}
function star(x, y, r, angle, color, n = 8) {
  local(x, y, angle, 1, () => {
    for (let k = 0; k < n; k++) {
      c.rotate(Math.PI / n);
      rect(-r, -r * 0.105, 2 * r, r * 0.21, r * 0.09, color);
    }
  });
}
function picture(im, x, y, w, h, angle, z, round = 50, pan = 0) {
  local(x, y, angle, 1, () => {
    if (!im) {
      for (let i = 0; i < 9; i++)
        star(
          0,
          0,
          w * 0.32 - i * 26,
          z * (i + 1) * 0.65,
          [pop, vivid, pale][i % 3],
          6,
        );
      return;
    }
    c.beginPath();
    c.roundRect(-w / 2, -h / 2, w, h, round);
    c.clip();
    const s = Math.max(w / im.width, h / im.height) * z;
    const dx = (im.width * s - w) * 0.5 * pan;
    c.drawImage(
      im,
      (-im.width * s) / 2 + dx,
      (-im.height * s) / 2,
      im.width * s,
      im.height * s,
    );
  });
}
function bars(x, y, t, color) {
  for (let i = 0; i < 9; i++) {
    const h = 12 + 37 * Math.pow(Math.sin(t * 6 + i * 0.75), 2);
    rect(x + i * 12, y - h / 2, 7, h, 4, color);
  }
}
function signature(t, color) {
  star(94, 94, 32, t * 0.7, color, 6);
  line(project.brand, 151, 96, 46, color, 720, "left", 800);
  bars(910, 94, t, color);
}

// A bouncing product portrait. The colored tracks continue behind the photo.
function portrait(s, u, t, im, text) {
  const dark = s === 2 || s === 4;
  const bg = dark ? vivid : pale,
    fg = dark ? "white" : ink;
  rect(0, 0, 1080, 1440, 0, bg);
  signature(t, fg);
  for (let k = 0; k < 7; k++) {
    c.strokeStyle = dark ? "#ffffff30" : vivid;
    c.globalAlpha = dark ? 1 : 0.16;
    c.lineWidth = 4;
    c.beginPath();
    c.ellipse(
      540,
      907,
      560 + 26 * k + Math.sin(t * 3) * 20,
      333 + 35 * k,
      -0.28 + 0.07 * Math.sin(t * 2),
      0,
      tau,
    );
    c.stroke();
  }
  c.globalAlpha = 1;
  const enter = spring(u + 0.12);
  const a =
    (s % 2 ? 1 : -1) * (0.048 + 0.018 * Math.sin(t * 2) + 0.18 * (1 - enter));
  const bob = 12 * Math.cos(t * tau);
  local(540, 905 + bob + 270 * (1 - enter), a, 0.89 + 0.11 * enter, () => {
    rect(-480, -344, 970, 712, 70, ink);
    rect(-489, -360, 970, 712, 70, "white");
    picture(
      im,
      -4,
      -4,
      938,
      680,
      0,
      1.02 + (0.075 * u) / 3,
      60,
      0.25 * Math.sin(t),
    );
  });
  star(945, 577, 69, -t * 0.8, pop, 6);
  star(113, 1210, 55, t * 0.9, dark ? pop : vivid, 5);
  headline(text, 540, 341, 127, fg, u);
  for (let k = 0; k < 5; k++)
    rect(
      405 + k * 55,
      1348,
      k === s ? 47 : 21,
      19,
      10,
      k === s ? (dark ? pop : vivid) : fg,
    );
}

// A viewfinder follows the steps. Each shot travels across the stage on a beat.
function walkthrough(s, u, t, im, text) {
  rect(0, 0, 1080, 1440, 0, ink);
  for (let y = 165; y < 1330; y += 39)
    for (let x = 15; x < 1080; x += 39)
      rect(x, ((y + 15 * t) % 1190) + 148, 3, 3, 1, "#ffffff24");
  signature(t, "white");
  const progress = ease((u + 0.085) / 0.5);
  const slide = 1060 * (1 - progress);
  local(540 + slide, 610, 0, 1, () => {
    const h = im
      ? Math.min(748, Math.max(480, (984 * im.height) / im.width))
      : 660;
    const zoom = 1 + 0.095 * (s % 2 ? 1 - u / 3 : u / 3);
    const target = project.films[1].points?.[s];
    if (im && target) {
      const reveal = ease((u - 0.42) / 1.05);
      const scale =
        Math.max(958 / im.width, h / im.height) * (1 + 1.08 * reveal);
      const w2 = im.width * scale,
        h2 = im.height * scale;
      const x = Math.max(479 - w2, Math.min(-479, -w2 * target[0]));
      const y = Math.max(h / 2 - h2, Math.min(-h / 2, -h2 * target[1]));
      c.save();
      c.beginPath();
      c.roundRect(-479, -h / 2, 958, h, 24);
      c.clip();
      c.drawImage(im, x, y, w2, h2);
      c.globalAlpha = reveal;
      const cx = x + w2 * target[0],
        cy = y + h2 * target[1];
      for (const [width, color] of [
        [11, ink],
        [7, pop],
      ]) {
        c.beginPath();
        c.arc(cx, cy, 54 + 7 * Math.sin(t * 8), 0, tau);
        c.lineWidth = width;
        c.strokeStyle = color;
        c.stroke();
      }
      c.restore();
    } else picture(im, 0, 0, 958, h, 0, zoom, 24, 0.65 * Math.sin(t * 1.25));
    for (const x of [-1, 1])
      for (const y of [-1, 1]) {
        c.save();
        c.scale(x, y);
        rect(437, h / 2 + 14, 61, 7, 3, pop);
        rect(491, h / 2 - 40, 7, 61, 3, pop);
        c.restore();
      }
  });
  if (s > 0 && s < 4) {
    rect(67, 1040, 110, 64, 32, pop);
    line("0" + s, 122, 1074, 42, ink, 90);
  } else {
    star(110, 1075, 38, t, pop, 6);
  }
  for (let i = 0; i < 5; i++) {
    rect(214 + i * 161, 1071, 148, 7, 4, "#ffffff45");
    rect(214 + i * 161, 1071, 148 * clamp(t / 3 - i), 7, 4, pop);
  }
  headline(text, 540, 1240, 99, "white", u);
}

// A full-bleed color campaign with a moving strip of repeated type.
function campaign(s, u, t, im, text) {
  const bg = [vivid, pop, ink, pale, vivid][s],
    fg = [pale, ink, pop, vivid, "white"][s];
  rect(0, 0, 1080, 1440, 0, bg);
  const top = s % 2 === 0;
  const y = top ? 860 : 535;
  const a = ease((u + 0.12) / 0.5);
  const end = s === 4;
  if (end) {
    for (let i = 0; i < 15; i++) {
      local(540, 652, (i * tau) / 15 + t * 0.21, 1, () =>
        rect(0, 0, 820, 36, 18, "#ffffff15"),
      );
    }
    picture(
      im,
      540,
      520,
      800,
      580,
      Math.sin(t * 3) * 0.04,
      1.04 + 0.07 * Math.cos(t * 2.5),
      150,
    );
    line(project.brand, 540, 970, 142, fg, 935);
    headline(text, 540, 1170, 84, pop, u, 916);
  } else {
    for (let i = 2; i >= 0; i--) {
      const dir = s % 2 ? 1 : -1;
      local(
        540 + dir * (1 - a) * 600,
        y + 16 * Math.sin(t * 3),
        dir * (0.065 + 0.085 * i + 0.035 * Math.cos(t * 2)),
        1,
        () => {
          if (i)
            rect(
              -467,
              -326,
              934,
              652,
              41,
              i === 1 ? fg : [pop, vivid, vivid, ink][s],
            );
          else
            picture(im, 0, 0, 934, 652, 0, 1.11 + 0.08 * Math.cos(u * 1.9), 41);
        },
      );
    }
    star(934, y - 315, 78, t, ink, 7);
    star(934, y - 315, 68, t, pop, 7);
    headline(text, 540, top ? 277 : 1134, 146, fg, u);
  }
  local(540, top ? 1365 : 72, 0, 1, () => {
    font(48);
    const span = Math.min(610, c.measureText(project.brand).width) + 123;
    for (let x = -680 - ((t * 146) % span); x < 650; x += span) {
      star(x, 0, 22, t, fg, 5);
      line(project.brand, x + 58, 0, 48, fg, 610, "left");
    }
  });
}
function drawFrame(i, t) {
  const f = project.films[i],
    s = Math.min(4, Math.floor(t / 3)),
    u = t - s * 3;
  const im = images[f.shots?.[s] ?? (i + s) % images.length];
  c.save();
  [portrait, walkthrough, campaign][i](s, u, t, im, f.lines[s]);
  if ((s < 4 && u > 2.78) || (s > 0 && u < 0.19)) {
    const p = u > 2.78 ? (u - 2.78) / 0.22 : 1 + u / 0.19;
    const x = 540 + (p - 1) * 1380;
    local(x, 720, i === 0 ? -0.14 : i === 1 ? 0 : 0.15, 1, () => {
      rect(-724, -880, 1448, 1760, 0, pop);
      rect(-677, -880, 1354, 1760, 0, i === 1 ? vivid : ink);
      star(0, 0, 100, p * 1.36, pop, 6);
    });
  }
  c.restore();
  return canvas.toDataURL("image/jpeg", 0.94).split(",")[1];
}

// Cut the live screen recording edge to edge. No animated stills in this path.
const liveImage = new Image();
async function liveFrame(index, frame, cut, src) {
  liveImage.src = "data:image/jpeg;base64," + src;
  await liveImage.decode();
  const film = project.films[index],
    clip = project.clips[cut.clip];
  const kind = clip.kind,
    t = frame / 30,
    cue = cut.cue;
  const progress = (frame - cut.start) / (cut.end - cut.start);
  const phase = (frame - film.marks[cue]) / 30;
  const a = ease(progress),
    k = progress * progress * (3 - 2 * progress);
  const center = clip.point;
  const enter = clamp((frame - cut.start) / 6);
  const leave = clamp((cut.end - 1 - frame) / 5);
  const impact = frame < 6 ? 0 : Math.pow(1 - Math.min(enter, leave), 2);
  const pulse = 0.5 - 0.5 * Math.cos(progress * Math.PI);
  const final = cue === 4;
  let x = center[0],
    y = center[1],
    zoom = 1.04 + 0.12 * k;
  if (kind === "type") {
    zoom = (index === 1 ? 1.72 : 1.92) + 0.25 * Math.sin(progress * Math.PI);
    x = 0.16 + 0.35 * k;
    y = 0.274;
  } else if (kind === "result") {
    zoom = 2.73 + 0.43 * k;
    x = center[0] + 0.035 * (1 - 2 * k);
    y = center[1];
  } else if (kind === "detail") {
    zoom = index === 0 && !final ? 1.98 - 0.43 * k : 1.33 + 0.33 * k;
    x = 0.292;
    y = 0.515;
  } else if (kind === "browse") {
    x = 0.72 - 0.4 * pulse;
    y = 0.37 + 0.19 * k;
    zoom = 1.31 + 0.25 * pulse;
  } else if (kind === "style" || kind === "choose") {
    zoom = 1.15 + (1 - a) * 0.35 + 0.08 * k;
    x = 0.5 + (center[0] - 0.5) * (1 - k);
    y = 0.49;
  } else if (kind === "generate") {
    zoom = 1.71 + 0.37 * (1 - k);
    x = 0.94 - 0.09 * k;
    y = center[1];
  } else if (kind === "scroll") {
    x = 0.48 + 0.05 * k;
    zoom = 1.04 + 0.08 * Math.sin(progress * Math.PI);
  } else if (kind === "explore") {
    zoom = 1.31 + 0.21 * k;
    x = 0.3 + 0.4 * k;
  } else {
    x = 0.5 + (x - 0.5) * Math.sin(progress * Math.PI);
    y = 0.5 + (y - 0.5) * Math.sin(progress * Math.PI);
    zoom = 1.01 + 0.19 * Math.sin(progress * Math.PI);
  }
  const accent = ["#dfff48", "#74efe5", "#ffcc96"][index];
  const w = liveImage.width,
    h = liveImage.height;
  const s = Math.max(1080 / w, 1440 / h) * zoom * (1 + impact * 0.18);
  const cw = w * s,
    ch = h * s;
  const dx = Math.max(1080 - cw, Math.min(0, 540 - cw * x));
  const dy = Math.max(1440 - ch, Math.min(0, 665 - ch * y));
  c.save();
  c.imageSmoothingQuality = "high";
  c.drawImage(liveImage, dx, dy, cw, ch);
  // Split the RGB highlights for a few frames as the camera changes direction.
  if (impact > 0 && frame > 0 && frame < 445) {
    c.save();
    c.globalAlpha = 0.34 * impact;
    c.globalCompositeOperation = "screen";
    c.drawImage(liveImage, dx + impact * 103, dy + impact * 15, cw, ch);
    c.restore();
  }
  const shade = c.createLinearGradient(0, 0, 0, 1440);
  shade.addColorStop(0, "rgba(4,5,8,.94)");
  shade.addColorStop(0.21, "rgba(4,5,8,.03)");
  shade.addColorStop(0.6, "rgba(4,5,8,0)");
  shade.addColorStop(0.84, "rgba(4,5,8,.78)");
  shade.addColorStop(1, "rgba(4,5,8,.99)");
  rect(0, 0, 1080, 1440, 0, shade);
  // Subtle film gates and an animated wordmark stay outside the pointer path.
  c.save();
  local(76, 86, t * 0.45, 1, () =>
    star(0, 0, 28, 0, accent, index === 1 ? 4 : 6),
  );
  line(project.brand, 130, 87, 46, "white", 710, "left");
  for (let i = 0; i < 13; i++) {
    const height = 9 + 30 * Math.pow(Math.sin(t * 7 + i * 0.61), 2);
    rect(902 + i * 10, 86 - height / 2, 5, height, 2, accent);
  }
  c.restore();
  const msg = film.lines[cue];

  c.save();
  c.shadowColor = "#0009";
  c.shadowBlur = 16;
  if (index === 0) {
    const count = [...msg].length;
    const lift = 105 * (1 - ease((phase + 0.06) / 0.38));
    local(540, 1194 + lift, 0, 1 + 0.075 * Math.exp(-phase * 5), () => {
      line(msg, 0, 0, count < 8 ? 115 : 96, "#fff", 950);
      rect(-420, 95, 840 * ease((phase + 0.02) / 0.65), 9, 5, accent);
    });
  } else if (index === 1) {
    const slide = 130 * (1 - ease((phase + 0.04) / 0.4));
    line("0" + (cue + 1), 60, 1115, 74, accent, 170, "left");
    rect(197, 1112, 800, 3, 1, "#ffffff60");
    rect(
      197,
      1110,
      800 * clamp((phase * 30) / (film.marks[cue + 1] - film.marks[cue])),
      7,
      2,
      accent,
    );
    line(msg, 60 + slide, 1245, 90, "white", 950, "left");
  } else {
    local(540, final ? 1170 : 1180, 0, 1, () => {
      if (final) line(project.brand, 0, -60, 116, "white", 925);
      headline(msg, 0, final ? 69 : 0, final ? 70 : 107, accent, phase, 942);
    });
  }
  c.restore();
  if (frame > 444) {
    c.globalAlpha = (frame - 444) / 6;
    rect(0, 0, 1080, 1440, 0, "black");
  }
  c.restore();
  return canvas.toDataURL("image/jpeg", 0.94).split(",")[1];
}
