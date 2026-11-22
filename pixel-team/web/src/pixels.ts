// Original code-drawn pixel art. No Pixel Agents sprites or assets are copied.
type C = CanvasRenderingContext2D;
export const WORLD_W = 768,
  WORLD_H = 448;
export const homes: Record<string, { x: number; y: number }> = {
  supervisor: { x: 269, y: 191 },
  developer: { x: 113, y: 274 },
  qa: { x: 397, y: 274 },
  devops: { x: 113, y: 387 },
  security: { x: 397, y: 387 },
};
const r = (c: C, x: number, y: number, w: number, h: number, color: string) => {
  c.fillStyle = color;
  c.fillRect(Math.round(x), Math.round(y), w, h);
};
function shadow(c: C, x: number, y: number, w: number, h: number) {
  r(c, x, y, w, h, "#292b3044");
}
export function character(
  c: C,
  x: number,
  y: number,
  color: string,
  id: string,
  step = 0,
  selected = false,
) {
  x = Math.round(x);
  y = Math.round(y);
  shadow(c, x - 8, y + 1, 17, 4);
  if (selected) {
    r(c, x - 12, y + 4, 25, 2, "#d7ecb6");
    r(c, x - 14, y - 1, 2, 5, "#d7ecb6");
    r(c, x + 13, y - 1, 2, 5, "#d7ecb6");
  }
  const hair =
    (
      {
        supervisor: "#564636",
        developer: "#302e35",
        qa: "#957b59",
        devops: "#7c4c37",
        security: "#3e343b",
      } as Record<string, string>
    )[id] || "#302e35";
  const skin =
    id === "devops" ? "#bc8c68" : id === "security" ? "#d8a88c" : "#edc4a0";
  // Shoes, alternating walking frames, trousers.
  r(c, x - 6, y - 5, 5, 6, "#313744");
  r(c, x + 2, y - 5 + (step % 2), 5, 6, "#313744");
  r(c, x - 7, y, 7, 3, "#292c34");
  r(c, x + 2, y + (step % 2), 7, 3, "#292c34");
  r(c, x - 8, y - 18, 17, 14, color);
  r(c, x - 8, y - 18, 3, 13, "#00000018");
  r(c, x - 11, y - 15 + (step % 2), 3, 9, color);
  r(c, x + 9, y - 15, 3, 9, color);
  r(c, x - 11, y - 7 + (step % 2), 3, 4, skin);
  r(c, x + 9, y - 7, 3, 4, skin);
  r(c, x - 3, y - 21, 6, 5, skin);
  r(c, x - 8, y - 34, 17, 16, hair);
  r(c, x - 7, y - 28, 15, 12, skin);
  r(c, x - 10, y - 31, 3, 12, hair);
  r(c, x - 7, y - 35, 13, 8, hair);
  r(c, x + 6, y - 32, 4, 7, hair);
  r(c, x - 4, y - 25, 2, 2, "#34343a");
  r(c, x + 3, y - 25, 2, 2, "#34343a");
  r(c, x, y - 20, 3, 1, "#a77663");
  if (id === "supervisor") {
    r(c, x - 6, y - 27, 5, 4, "#504d4a");
    r(c, x + 1, y - 27, 5, 4, "#504d4a");
    r(c, x - 1, y - 26, 2, 1, "#504d4a");
    r(c, x - 5, y - 26, 3, 1, "#b4c1b9");
    r(c, x + 2, y - 26, 3, 1, "#b4c1b9");
  }
  if (id === "qa") {
    r(c, x - 10, y - 28, 3, 17, hair);
    r(c, x + 8, y - 28, 3, 17, hair);
    r(c, x + 8, y - 31, 3, 3, "#c8a4d4");
  }
  if (id === "security") {
    r(c, x - 11, y - 27, 3, 9, "#3b444e");
    r(c, x + 10, y - 27, 3, 9, "#3b444e");
    r(c, x - 10, y - 33, 21, 2, "#3b444e");
  }
  if (id === "devops") {
    r(c, x - 9, y - 36, 19, 5, "#638a76");
    r(c, x - 11, y - 32, 23, 3, "#446855");
  }
  r(c, x - 2, y - 16, 4, 2, "#ffffff40");
}
function plant(c: C, x: number, y: number, size = 1) {
  c.save();
  c.translate(x, y);
  c.scale(size, size);
  shadow(c, -10, 2, 22, 4);
  r(c, -8, -12, 16, 15, "#6e5144");
  r(c, -10, -14, 20, 4, "#a0795c");
  r(c, -5, -10, 4, 11, "#b18b69");
  r(c, -2, -39, 4, 27, "#47684c");
  r(c, -14, -31, 4, 11, "#527459");
  r(c, -10, -27, 10, 8, "#659069");
  r(c, 3, -34, 10, 7, "#5c865e");
  r(c, 10, -39, 4, 10, "#719a6e");
  r(c, -7, -43, 7, 10, "#7da578");
  r(c, -18, -36, 7, 6, "#45654c");
  r(c, -15, -22, 12, 6, "#3f6349");
  r(c, 1, -23, 14, 6, "#73936c");
  c.restore();
}
function bookshelf(c: C, x: number, y: number, w = 90) {
  shadow(c, x + 3, y + 6, w, 48);
  r(c, x, y, w, 45, "#51413d");
  r(c, x + 3, y + 3, w - 6, 38, "#352f32");
  for (let shelf = 0; shelf < 2; shelf++) {
    for (let i = 0; i < 10; i++) {
      const h = 10 + ((i * 7) % 7);
      r(
        c,
        x + 6 + i * 7,
        y + 7 + shelf * 18,
        4,
        h,
        ["#a66e63", "#a99468", "#7c9990", "#73839b", "#b8ac87"][i % 5],
      );
      r(c, x + 7 + i * 7, y + 10 + shelf * 18, 2, 1, "#dfc49c");
    }
    r(c, x + 1, y + 20 + shelf * 18, w - 2, 3, "#957654");
  }
  r(c, x, y - 2, w, 4, "#ad8e66");
  r(c, x + 3, y + 42, 5, 6, "#3e3532");
  r(c, x + w - 8, y + 42, 5, 6, "#3e3532");
}
function windowFrame(c: C, x: number, y: number) {
  r(c, x - 3, y - 3, 94, 51, "#1d2c35");
  r(c, x, y, 88, 44, "#b6a282");
  r(c, x + 3, y + 3, 82, 38, "#8da8b2");
  r(c, x + 3, y + 24, 82, 17, "#688c7e");
  r(c, x + 8, y + 18, 18, 7, "#80a493");
  r(c, x + 17, y + 12, 9, 8, "#80a493");
  r(c, x + 48, y + 22, 27, 19, "#486d68");
  r(c, x + 61, y + 14, 10, 12, "#486d68");
  r(c, x + 40, y, 4, 44, "#b6a282");
  r(c, x, y + 20, 88, 3, "#b6a282");
  r(c, x - 5, y + 43, 98, 4, "#c4ac86");
  r(c, x + 5, y + 3, 8, 15, "#d7e4da44");
}
function desk(c: C, x: number, y: number, color: string, screenOn = false) {
  shadow(c, x - 3, y + 43, 101, 10);
  r(c, x + 5, y + 32, 5, 26, "#514942");
  r(c, x + 81, y + 32, 5, 26, "#514942");
  r(c, x - 2, y + 3, 96, 39, "#6a4f40");
  r(c, x - 2, y, 96, 35, "#bf9971");
  r(c, x + 1, y + 2, 90, 2, "#d1ad82");
  r(c, x + 1, y + 34, 90, 4, "#88654b");
  r(c, x + 28, y - 23, 36, 28, "#252f39");
  r(c, x + 30, y - 22, 32, 23, "#9baba9");
  r(c, x + 32, y - 20, 28, 19, "#263f45");
  r(c, x + 34, y - 18, 24, 1, "#425b59");
  if (screenOn) {
    for (let i = 0; i < 4; i++)
      r(
        c,
        x + 35,
        y - 14 + i * 3,
        9 + (i % 3) * 5,
        1,
        i % 2 ? "#9cbb9c" : "#7d97af",
      );
  } else {
    r(c, x + 43, y - 12, 7, 5, "#738d88");
    r(c, x + 45, y - 15, 3, 3, "#738d88");
  }
  r(c, x + 43, y + 4, 6, 5, "#535e62");
  r(c, x + 38, y + 9, 17, 3, "#84908e");
  r(c, x + 29, y + 17, 33, 8, "#5f625e");
  r(c, x + 30, y + 17, 30, 5, "#b7b7a2");
  for (let i = 0; i < 8; i++) r(c, x + 32 + i * 3, y + 18, 1, 3, "#8c9286");
  r(c, x + 66, y + 17, 5, 7, "#cdc6ae");
  r(c, x + 11, y + 15, 10, 12, color);
  r(c, x + 20, y + 18, 3, 6, color);
  r(c, x + 12, y + 15, 8, 2, "#51483e");
  r(c, x + 79, y + 8, 9, 15, "#bfc2ad");
  r(c, x + 80, y + 10, 6, 1, "#8c9b8a");
  r(c, x + 80, y + 13, 6, 1, "#8c9b8a");
  // Empty chair, actual characters are independently depth-sorted.
  r(c, x + 34, y + 47, 24, 17, "#3b4948");
  r(c, x + 36, y + 45, 20, 12, "#7f9d8c");
  r(c, x + 37, y + 58, 18, 5, "#638574");
  r(c, x + 44, y + 64, 4, 5, "#474c47");
}
function lounge(c: C) {
  r(c, 529, 125, 201, 173, "#394952");
  r(c, 533, 129, 193, 165, "#647a80");
  r(c, 537, 133, 185, 157, "#6b8286");
  for (let i = 0; i < 3; i++) {
    r(c, 538 + i * 3, 133 + i * 3, 183 - i * 6, 1, "#8c9a9444");
    r(c, 538 + i * 3, 288 - i * 3, 183 - i * 6, 1, "#8c9a9444");
  }
  // Sofa and pillows.
  shadow(c, 571, 167, 130, 14);
  r(c, 568, 143, 132, 34, "#6b6650");
  r(c, 571, 139, 126, 28, "#b49a68");
  r(c, 574, 144, 120, 20, "#c8ae77");
  r(c, 567, 148, 9, 34, "#9a8058");
  r(c, 692, 148, 9, 34, "#9a8058");
  r(c, 577, 164, 113, 16, "#b69a66");
  r(c, 580, 180, 4, 4, "#514b43");
  r(c, 685, 180, 4, 4, "#514b43");
  r(c, 580, 147, 20, 15, "#8faba0");
  r(c, 665, 148, 18, 14, "#c3b6a0");
  r(c, 603, 147, 27, 13, "#b79b69");
  // Lounge table.
  shadow(c, 594, 236, 83, 8);
  r(c, 594, 203, 78, 35, "#795c47");
  r(c, 592, 199, 80, 33, "#bc996d");
  r(c, 596, 202, 72, 26, "#c7a579");
  r(c, 603, 209, 18, 13, "#9a8175");
  r(c, 603, 209, 16, 11, "#e2d2b0");
  r(c, 605, 212, 12, 1, "#9d9f88");
  r(c, 645, 207, 9, 10, "#e5d9b8");
  r(c, 648, 208, 4, 3, "#765a48");
  r(c, 653, 210, 3, 5, "#e5d9b8");
  r(c, 545, 216, 31, 43, "#8e6d66");
  r(c, 541, 220, 10, 32, "#ad8279");
  r(c, 548, 220, 22, 29, "#bf9687");
  r(c, 547, 248, 25, 12, "#a77b70");
  plant(c, 718, 196, 0.75);
}
function kitchen(c: C) {
  for (let y = 321; y < 416; y += 16)
    for (let x = 524; x < 736; x += 16)
      r(
        c,
        x,
        y,
        16,
        16,
        ((x - 524) / 16 + (y - 321) / 16) % 2 ? "#8c9590" : "#a9afa1",
      );
  r(c, 526, 308, 208, 28, "#5c6159");
  r(c, 526, 303, 208, 10, "#cec8ad");
  r(c, 530, 314, 62, 20, "#a19372");
  r(c, 597, 314, 62, 20, "#a19372");
  r(c, 664, 314, 66, 20, "#a19372");
  r(c, 557, 317, 12, 2, "#4f5e56");
  r(c, 623, 317, 12, 2, "#4f5e56");
  r(c, 687, 317, 12, 2, "#4f5e56");
  // Espresso machine, sink, a small fridge.
  r(c, 540, 283, 26, 24, "#283b40");
  r(c, 543, 284, 20, 17, "#c0c4b2");
  r(c, 546, 289, 14, 10, "#384d4c");
  r(c, 547, 300, 11, 5, "#efe3c9");
  r(c, 545, 304, 16, 2, "#456055");
  r(c, 611, 305, 31, 5, "#7b8d86");
  r(c, 614, 306, 25, 3, "#4a6666");
  r(c, 627, 297, 3, 10, "#c2cac2");
  r(c, 629, 296, 6, 3, "#c2cac2");
  r(c, 696, 266, 31, 41, "#4d5a57");
  r(c, 699, 267, 27, 37, "#bdc3b4");
  r(c, 701, 283, 23, 2, "#8a9b90");
  r(c, 701, 275, 2, 5, "#6b7a70");
  r(c, 701, 290, 2, 7, "#6b7a70");
  r(c, 548, 360, 63, 35, "#594b40");
  r(c, 545, 356, 67, 31, "#c09d73");
  r(c, 552, 361, 53, 2, "#d3b88c");
  for (const x of [552, 592]) {
    r(c, x, 390, 14, 16, "#4f6355");
    r(c, x - 2, 389, 18, 6, "#829a7d");
  }
}
export function room(c: C, grid: boolean) {
  r(c, 0, 0, WORLD_W, WORLD_H, "#182127");
  // Footing and wall thickness.
  shadow(c, 31, 36, 719, 397);
  r(c, 21, 24, 726, 400, "#111b21");
  r(c, 27, 29, 714, 387, "#303d46");
  r(c, 33, 36, 702, 70, "#414c53");
  r(c, 33, 36, 702, 3, "#526068");
  r(c, 33, 101, 702, 8, "#242e34");
  // Boards are deliberately hand-colored, not smooth gradients.
  for (let y = 109; y < 416; y += 14) {
    r(
      c,
      33,
      y,
      702,
      14,
      ["#94775c", "#997c60", "#9c7e61", "#927458"][((y - 109) / 14) % 4],
    );
    r(c, 33, y + 13, 702, 1, "#796149");
    for (let x = 33 + (((y - 109) / 14) % 2) * 31; x < 735; x += 62) {
      r(c, x, y, 1, 14, "#80674d");
      r(c, x + 8, y + 4, 28, 1, "#c0a17c22");
      r(c, x + 25, y + 9, 18, 1, "#604c3922");
    }
  }
  r(c, 33, 109, 702, 7, "#00000013");
  windowFrame(c, 70, 47);
  bookshelf(c, 183, 47, 88);
  windowFrame(c, 321, 47);
  // Noticeboard, framed botanical print, analog clock.
  r(c, 449, 47, 44, 43, "#b09068");
  r(c, 452, 50, 38, 37, "#777e69");
  r(c, 457, 55, 12, 15, "#d8d0ac");
  r(c, 473, 58, 10, 13, "#b5c4ae");
  r(c, 461, 75, 16, 7, "#d6af8b");
  r(c, 556, 48, 33, 39, "#a78662");
  r(c, 560, 52, 25, 31, "#b8bd9e");
  r(c, 569, 61, 4, 18, "#677b5a");
  r(c, 565, 64, 12, 6, "#789068");
  r(c, 628, 48, 25, 25, "#b2a58b");
  r(c, 631, 51, 19, 19, "#e2d8bc");
  r(c, 639, 54, 2, 9, "#47534f");
  r(c, 640, 62, 6, 2, "#47534f");
  // Room divider with an opening. Divider's top face reads as a pixel wall.
  r(c, 501, 105, 17, 145, "#25343c");
  r(c, 501, 105, 5, 142, "#536269");
  r(c, 501, 250, 17, 4, "#7a8986");
  r(c, 501, 315, 17, 101, "#25343c");
  r(c, 501, 315, 5, 101, "#536269");
  r(c, 501, 315, 17, 4, "#7a8986");
  r(c, 501, 254, 4, 61, "#967d61");
  lounge(c);
  kitchen(c);
  // Workspace rug, pin-stripes and station furniture.
  r(c, 190, 125, 158, 96, "#687e73");
  r(c, 194, 129, 150, 88, "#75897b");
  r(c, 197, 132, 144, 1, "#a2b49b");
  r(c, 197, 211, 144, 1, "#a2b49b");
  desk(c, 224, 130, "#b9a17c");
  desk(c, 68, 213, "#96a9bc");
  desk(c, 352, 213, "#b5a0c5");
  desk(c, 68, 326, "#8fae9e");
  desk(c, 352, 326, "#c5998f");
  plant(c, 54, 185, 1);
  plant(c, 481, 199, 0.85);
  plant(c, 46, 401, 0.8);
  plant(c, 717, 92, 0.7);
  // Books, a water dispenser and a pet bed make the office feel inhabited.
  r(c, 202, 334, 28, 47, "#38464b");
  r(c, 206, 344, 20, 28, "#b0b9af");
  r(c, 209, 329, 14, 18, "#91b0b4");
  r(c, 210, 326, 12, 3, "#bac8bf");
  r(c, 211, 356, 3, 3, "#8cabc1");
  r(c, 218, 356, 3, 3, "#bd8e85");
  r(c, 446, 389, 32, 14, "#755b58");
  r(c, 449, 387, 26, 12, "#af8e7b");
  r(c, 453, 389, 18, 7, "#907365");
  r(c, 298, 349, 26, 19, "#695846");
  r(c, 295, 347, 32, 5, "#a18a64");
  r(c, 301, 350, 2, 15, "#b5a57d");
  // Foreground edge.
  r(c, 27, 416, 714, 7, "#4a4640");
  r(c, 27, 423, 714, 5, "#101a21");
  if (grid) {
    for (let x = 33; x < 735; x += 16) r(c, x, 109, 1, 307, "#f2f6da18");
    for (let y = 109; y < 416; y += 16) r(c, 33, y, 702, 1, "#f2f6da18");
  }
}
export function cat(c: C, t: number) {
  const x = 460,
    y = 393;
  r(c, x - 7, y - 9, 17, 10, "#b9a68c");
  r(c, x - 8, y - 13, 9, 8, "#c6b297");
  r(c, x - 8, y - 16, 3, 5, "#c6b297");
  r(c, x - 2, y - 15, 3, 4, "#c6b297");
  r(c, x - 7, y - 10, 2, 1, "#56534b");
  r(c, x + 10, y - 6, 5, 3, "#b9a68c");
  r(c, x + 13, y - 8 - Math.floor(Math.sin(t) * 1), 3, 4, "#b9a68c");
}
