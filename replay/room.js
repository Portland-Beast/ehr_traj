/* The scene is composed on a 320 × 130 pixel grid, then enlarged without smoothing. */
(() => {
  const canvas = document.getElementById("room");
  const screen = canvas.getContext("2d");
  const width = 320;
  const height = 130;
  const layer = () => Object.assign(document.createElement("canvas"), { width, height });
  const scenery = layer();
  const frame = layer();
  let g = scenery.getContext("2d");

  const c = {
    ink: "#32394c", contour: "#454b5d", metal: "#86959c", pale: "#ccd4c7",
    white: "#fbf2d9", paper: "#eadcbb", warm: "#ccaf84", coral: "#d88265",
    mint: "#a2c8b0", teal: "#5d968a", jade: "#397576", deep: "#355964",
    floor: "#a4aec0", shade: "#8996ad", plum: "#697389", gold: "#f7b84d",
    glow: "#ffe8a3", hair: "#57464a", skin: "#dca583", cheek: "#bb7c69"
  };

  function rect(x, y, w, h, color) {
    g.fillStyle = color;
    g.fillRect(Math.round(x), Math.round(y), w, h);
  }
  // Integral stair-steps keep the same pixel edges across outlines, light and shadow.
  function line(x, y, endX, endY, color, size = 1) {
    const dx = Math.abs(endX - x), sx = x < endX ? 1 : -1;
    const dy = -Math.abs(endY - y), sy = y < endY ? 1 : -1;
    let err = dx + dy;
    for (;;) {
      rect(x, y, size, size, color);
      if (x === endX && y === endY) break;
      const twice = 2 * err;
      if (twice >= dy) { err += dy; x += sx; }
      if (twice <= dx) { err += dx; y += sy; }
    }
  }
  function poly(points, color) {
    const ys = points.map(p => p[1]);
    for (let y = Math.min(...ys); y < Math.max(...ys); y++) {
      const hits = [];
      const sample = y + 0.5;
      for (let i = 0; i < points.length; i++) {
        const [x1, y1] = points[i], [x2, y2] = points[(i + 1) % points.length];
        if ((y1 <= sample && y2 > sample) || (y2 <= sample && y1 > sample))
          hits.push(x1 + (sample - y1) * (x2 - x1) / (y2 - y1));
      }
      hits.sort((a, b) => a - b);
      for (let i = 0; i + 1 < hits.length; i += 2) {
        const left = Math.ceil(hits[i] - 0.5);
        rect(left, y, Math.ceil(hits[i + 1] - 0.5) - left, 1, color);
      }
    }
  }
  function ellipse(x, y, rx, ry, color) {
    for (let d = -ry; d <= ry; d++) {
      const r = Math.round(rx * Math.sqrt(1 - d * d / ((ry + 0.25) ** 2)));
      rect(x - r, y + d, 2 * r + 1, 1, color);
    }
  }
  function panel(x, y, w, h, face, light, dark = c.contour) {
    rect(x, y, w, h, dark);
    rect(x + 1, y + 1, w - 2, h - 2, face);
    rect(x + 1, y + 1, w - 2, 1, light);
    rect(x + 1, y + 1, 1, h - 2, light);
  }
  function cross(x, y, unit, color) {
    rect(x + unit, y, unit, unit * 3, color);
    rect(x, y + unit, unit * 3, unit, color);
  }
  function plant(x, y, size) {
    const leaf = (points, color) => poly(points.map(([a,b]) => [x + a * size, y + b * size]), color);
    leaf([[-1,0],[-6,-3],[-8,-9],[-4,-8],[0,-3]], "#527568");
    leaf([[0,0],[-3,-9],[0,-13],[2,-9],[1,-3]], "#567d6b");
    leaf([[1,-1],[2,-8],[7,-11],[6,-5],[2,-1]], "#618b70");
    leaf([[0,-1],[-5,-6],[-3,-7],[1,-3]], "#94b77b");
    leaf([[1,-2],[5,-9],[7,-9],[4,-4]], "#a3ba7a");
    rect(x - 4 * size, y, 9 * size, 2 * size, "#dbae82");
    leaf([[-3,2],[4,2],[3,7],[-2,7]], "#a76f61");
    rect(x - 2 * size, y + 2 * size, 2 * size, 4 * size, "#d98f72");
  }
  function windowAt(x, y, w, h) {
    rect(x + 2, y + 2, w, h, "#a3b0a0");
    panel(x, y, w, h, "#f5dfae", "#fcf0cf", "#7e9891");
    const ix = x + 3, iy = y + 3, iw = w - 6, ih = h - 7;
    rect(ix, iy, iw, ih, "#a6c9c2");
    rect(ix, iy + Math.floor(ih * .43), iw, Math.ceil(ih * .57), "#e2d7ac");
    // A peach horizon and distant rooftops show between the mullions.
    rect(ix, iy + Math.floor(ih*.27), iw, 2, "#bdcec0");
    rect(ix, iy + Math.floor(ih*.42), iw, 3, "#edcfaa");
    const skyline = [7,5,9,12,7,13,10,5,11,8,6,13,9];
    for (let j = 0; j < iw; j += 6) {
      const k = (j / 6) % skyline.length;
      const n = Math.min(ih - 3, skyline[k]);
      const by = iy + ih - n;
      rect(ix + j, by, Math.min(5, iw-j), n, k % 2 ? "#a7b7a3" : "#92aea1");
      if (j + 3 < iw && n > 8) rect(ix + j + 2, by + 3, 1, 2, "#d8d1a9");
    }
    for (let j = 9; j < iw - 2; j += 21) {
      rect(ix + j, iy + 3, 8, 1, "#e9e2bf");
      rect(ix + j + 3, iy + 2, 3, 1, "#e9e2bf");
    }
    for (let j = 14; j < iw; j += 18) {
      rect(ix + j, iy, 2, ih, "#ebdcb8");
      rect(ix + j + 2, iy, 1, ih, "#91a99b");
    }
    rect(ix, iy + 9, iw, 1, "#e6d7b1");
    rect(x-1, y+h-2, w+2, 2, "#e6d6ad");
    rect(x, y+h, w+1, 1, "#7f968d");
  }
  function wallAndFloor() {
    rect(0, 0, width, 83, "#cddac3");
    rect(0, 8, width, 17, "#e0e2c6");
    rect(0, 25, width, 19, "#d9e0c4");
    // Glancing sunlight forms stepped patches on the plaster above the bed.
    poly([[23,8],[59,8],[95,48],[63,48]], "#e1e1c2");
    poly([[68,8],[80,8],[108,39],[108,48],[103,48]], "#e2e2c3");
    rect(0, 0, width, 5, "#b3c3ad");
    rect(0, 5, width, 2, "#eee9cc");
    rect(0, 7, width, 1, "#c1ccb4");
    rect(0, 48, width, 30, "#a1beac");
    rect(0, 49, width, 2, "#cfdbc2");
    rect(0, 53, width, 2, "#87a696");
    rect(0, 74, width, 4, "#778f87");
    rect(0, 77, width, 2, "#5b7379");
    rect(0, 79, width, 51, c.floor);
    rect(0,79,width,6,"#8e9aa9");rect(0,85,width,8,"#9aa6b8");
    rect(0,104,width,13,"#aab3c4");rect(0,117,width,13,"#b0b8c8");
    const levels = [79,85,93,104,117,130];
    levels.slice(0,-1).forEach((y,i) => {
      const next = levels[i+1], spacing = [26,29,33,38,42][i];
      rect(0, y, width, 1, "#909caf");
      for (let x = -spacing + (i%2)*14; x < width; x += spacing) {
        line(x, y+1, x-4, next-1, "#95a2b5");
        if (i > 1) rect(x+5, y+2, Math.max(2,spacing-11), 1,"#c2c4cd");
      }
    });
    // Long afternoon light reaches from the left windows into the ward.
    g.globalAlpha = .43;
    for (const x of [2,31,57]) poly([[x,79],[x+14,79],[x+38,106],[x+15,106]], "#f8dfa8");
    g.globalAlpha = 1;
    for (const x of [108,213]) {
      rect(x, 8, 4, 68,"#c4d1b9");
      rect(x, 51, 4, 25,"#92ae9c");
      rect(x+1, 8, 1, 40,"#e4e5c9");
      rect(x+2,79,5,1,"#859392");
    }
    windowAt(13,14,83,32);
    windowAt(140,13,54,24);
    // A compact hanging light gives the consultation station a different silhouette.
    g.globalAlpha=.30;poly([[241,20],[254,20],[280,70],[216,70]],"#fff0bb");g.globalAlpha=1;
    rect(246,0,2,13,"#748785");
    poly([[242,12],[252,12],[256,17],[238,17]],"#678c83");
    rect(237,17,20,2,c.deep); rect(240,19,14,2,"#fae0a0");
    // Wall-mounted emergency button and paper chart.
    panel(114,28,14,14,"#f0d7a6","#f5e4c0","#ad9d81");
    cross(118,32,2,c.coral);
    // Flush clock above the dividing pier.
    ellipse(205,22,6,6,"#99a899");ellipse(204,21,6,6,"#617e7c");
    ellipse(204,21,5,5,"#f3e5bf");rect(204,17,1,2,"#a9a687");
    rect(204,20,1,3,c.deep);rect(202,20,2,1,c.deep);
    // A chart rack and switches beside the consultation shelf.
    panel(266,31,9,12,"#aab6a0","#c7cbb0","#82998c");
    rect(268,29,6,10,"#ead6a8");rect(269,32,4,1,"#ad9d80");
    rect(269,35,3,1,"#ad9d80");rect(267,38,9,4,"#819e91");
  }

  function wheels(x, y) {
    rect(x, y, 4, 2, c.contour);rect(x+1,y+2,2,1,c.ink);
    rect(x+1,y,1,1,c.metal);
  }
  function bedside() {
    // Stacked folds on the curtain, with scallops along the bottom edge.
    rect(1,11,42,2,c.deep); rect(3,10,41,1,"#ded4b5");
    for (let x=1; x<20; x+=4) {
      rect(x+1,13,1,3,"#637e77");rect(x,16,4,42-x%3,"#66978e");
      rect(x,16,2,44-x%3,"#80b0a1");rect(x+1,18,1,38,"#9bc0a7");
    }
    // Stronger folds and tieback silhouette where the curtain gathers.
    poly([[0,16],[5,16],[4,39],[2,47],[5,61],[0,63]],"#478181");
    poly([[5,16],[8,16],[7,39],[5,47],[8,60],[5,60],[3,47]],"#7db1a0");
    rect(0,46,8,2,"#bdad7f");rect(6,48,1,5,"#a79779");
    // Headwall rail, vital signs monitor and plugged-in leads.
    panel(9,52,79,5,"#d9d6b8","#efe7ca","#93a298");
    [17,25,33].forEach((x,i)=>{rect(x,53,3,2,i===1?"#c38767":"#74928c");});
    line(76,59,77,70,"#768c88");line(77,70,69,76,"#768c88");
    panel(67,39,20,16,c.contour,"#bcc8be",c.deep);
    rect(70,42,14,9,"#284d56");rect(71,49,5,1,"#e2b06f");
    [[70,46,73,46],[73,46,75,43],[75,43,76,48],[76,48,78,45],[78,45,82,45]].forEach(a=>line(...a,"#9ad6af"));
    rect(74,55,3,4,"#78968a");rect(70,59,11,1,c.contour);
    // Bed in three-quarter view, on wheels.
    poly([[11,92],[73,88],[95,94],[89,98],[20,99]],"#8996a6");
    ellipse(51,98,37,2,"#8895a7");
    poly([[11,77],[19,70],[82,70],[90,77],[87,88],[9,88]],c.contour);
    poly([[12,75],[21,69],[79,69],[89,76],[80,80],[12,80]],"#e5e4cc");
    rect(13,79,73,5,"#a5bdab");rect(14,79,69,2,"#d4d9be");
    poly([[12,84],[80,84],[89,79],[89,84],[81,89],[12,89]],"#698988");
    rect(15,88,3,8,c.metal);rect(76,88,3,8,c.metal);
    wheels(14,95);wheels(75,95);
    poly([[15,73],[22,65],[36,66],[41,73],[33,78],[15,77]],"#fff0d0");
    // Visible face, dark fringe, blanket and characteristic folded edge.
    ellipse(29,69,6,5,c.hair);
    rect(25,66,7,2,"#705551");rect(26,68,8,4,"#e8b48b");rect(28,67,4,1,"#edc399");
    rect(31,68,1,1,c.ink);rect(32,70,3,1,"#b77e67");rect(32,71,5,2,"#d7aa85");
    rect(24,71,2,1,"#83655d");
    poly([[38,69],[46,66],[57,68],[64,70],[75,70],[82,75],[77,80],[37,80],[34,75]],"#568e89");
    poly([[38,69],[46,67],[55,69],[64,71],[76,71],[79,74],[72,77],[38,77]],"#92c1ac");
    line(43,69,39,76,"#c0d2af");line(61,70,67,73,"#77a999");
    line(53,69,57,71,"#a5c4aa");rect(62,74,9,1,"#7ba69c");
    rect(19,81,59,1,"#d9ddc5");rect(13,87,62,1,"#456e74");
    rect(19,84,57,2,"#c1ceb9");rect(22,79,2,6,"#758f8c");rect(67,79,2,6,"#758f8c");
    rect(8,68,3,18,c.contour);rect(8,68,2,14,"#adc1b3");rect(87,72,3,13,c.contour);rect(87,72,2,9,"#bad0ba");
    // IV pole.
    rect(97,42,2,43,"#829b94");rect(94,42,8,2,"#718783");
    panel(92,46,6,9,"#c2dbcb","#e5e9cd","#7d9d94");
    rect(94,50,2,3,"#99bcaf");line(94,55,94,67,"#8ca195");line(94,67,89,72,"#8ca195");
    rect(93,85,10,2,c.contour);wheels(92,87);wheels(100,87);
  }

  function shelfBooks(x,y,count) {
    const colors=["#7ba297","#c58268","#e2be80","#75909e","#93ad8e","#c69c80"];
    for(let i=0;i<count;i++) {
      const w=3+(i%3===0?1:0);
      const h=7+((i*3)%5);
      rect(x,y-h,w,h,colors[i%colors.length]);
      rect(x,y-h,1,h,"#71867e");rect(x+1,y-3,w-1,1,"#dbcba8");x+=w+1;
    }
  }
  function cabinet(x,y) {
    rect(x+2,y+2,18,29,"#80968f");
    panel(x,y,18,30,"#819f94","#c4cead","#657f79");
    for(let i=0;i<3;i++) {
      panel(x+2,y+2+i*9,14,8,"#9eb4a0","#c2c9aa","#6d8c83");
      rect(x+6,y+4+i*9,6,2,"#d7cead");rect(x+7,y+5+i*9,3,1,"#66867f");
    }
    rect(x+1,y+30,2,2,c.contour);rect(x+15,y+30,2,2,c.contour);
  }
  function desk(x,y,w) {
    poly([[x+3,y+18],[x+w-4,y+16],[x+w+5,y+21],[x+w-1,y+24],[x+2,y+24]],"#8d99a9");
    ellipse(x+w/2,y+23,Math.floor(w/2),2,"#909bad");
    rect(x+3,y+6,3,17,c.contour);rect(x+4,y+7,1,13,"#a2ada0");
    rect(x+w-6,y+6,3,17,c.contour);rect(x+w-5,y+7,1,13,"#a2ada0");
    poly([[x+3,y],[x+w-1,y],[x+w,y+4],[x+w-3,y+6],[x,y+6],[x,y+3]],"#8c766c");
    rect(x+2,y+1,w-3,2,"#d6b487");rect(x+1,y+3,w-1,2,"#b59070");
    rect(x+2,y+6,w-3,1,"#6f7978");
  }
  function archive() {
    cabinet(114,53);
    // Framed shelf and assorted labelled binders.
    rect(120,43,18,2,"#84968b");rect(121,42,17,1,"#b8a283");
    shelfBooks(121,42,4);
    desk(138,70,61);
    panel(146,45,28,22,"#81938d","#c0c7b0",c.contour);
    rect(148,47,24,16,"#325461");rect(150,49,20,2,"#73a49d");
    rect(150,53,4,6,"#b3c393");
    [13,9,12].forEach((n,i)=>rect(156,53+i*3,n,1,"#8bbbaa"));
    rect(157,67,5,3,c.contour);rect(152,70,15,1,"#687b7c");
    poly([[145,69],[160,69],[164,72],[146,72]],"#6e8887");
    rect(147,70,12,1,"#a1b5a3");rect(165,70,4,2,c.paper);
    panel(182,57,12,14,"#93a89a","#bbcab1","#6d8280");
    rect(184,60,7,1,"#5d7975");rect(184,63,7,1,"#6b8280");rect(189,68,2,1,"#d7cb83");
    panel(179,77,15,13,"#8ba399","#b0beaa","#657f7d");
    rect(181,82,11,1,"#69837d");rect(185,79,4,1,c.paper);rect(185,85,4,1,c.paper);
    plant(190,54,1);
    // Pull-out office chair with inset upholstery, spokes and casters.
    rect(161,83,2,12,c.contour);
    rect(153,82,13,4,"#537478");rect(153,82,12,1,"#85a098");
    panel(152,73,4,10,"#5b8080","#9daf9c","#4e6b71");
    rect(157,85,1,7,"#83938f");rect(159,86,2,8,"#697c80");
    line(160,93,153,96,"#637782");line(160,93,166,96,"#637782");
    wheels(152,96);wheels(166,96);
    // Manila folders, box numbers and small glints break up large flat faces.
    rect(137,67,6,3,"#cfaa71");rect(138,66,3,1,"#ead09a");
    rect(113,52,9,1,"#b7aa90");rect(116,50,12,2,"#dec9a0");
  }

  function openBook(x,y) {
    poly([[x,y+1],[x+3,y],[x+8,y+2],[x+12,y],[x+17,y+1],[x+16,y+7],[x+9,y+8],[x+7,y+8],[x,y+6]],"#647977");
    poly([[x,y],[x+3,y-1],[x+8,y+1],[x+8,y+6],[x+4,y+4],[x,y+5]],"#f7e8be");
    poly([[x+8,y+1],[x+12,y-1],[x+17,y],[x+15,y+5],[x+11,y+5],[x+8,y+7]],"#dfcc9e");
    rect(x+2,y+1,3,1,"#baad8c");rect(x+10,y+2,4,1,"#b6a482");
  }
  function consultation() {
    // Pinboard with a flow chart; individual sheets and connectors read at a glance.
    panel(224,28,34,23,"#bea580","#e3c593","#8f8c75");
    const chip=(x,y,w)=>{rect(x+1,y+1,w,5,"#a18f74");rect(x,y,w,5,"#ecdfb7");rect(x+1,y+1,w-2,1,"#8da69a");};
    line(234,36,239,36,"#887f71");line(239,35,239,44,"#887f71");
    rect(239,34,5,1,"#887f71");rect(239,44,5,1,"#887f71");
    chip(227,33,7);chip(244,32,9);chip(244,41,8);
    // Quiet supply / book alcove on the far right.
    panel(283,24,26,49,"#89988b","#c5bea0","#758a80");
    [40,55,70].forEach((level,i)=>{
      rect(286,level-12,20,12,"#728779");shelfBooks(287,level-1,i===1?3:4);
      rect(284,level,24,2,"#c2ae8b");rect(285,level+2,22,1,"#718278");
    });
    desk(218,74,60);
    openBook(224,69);rect(244,70,3,3,"#bd8a66");
    // Secondary report terminal and paper output tray.
    panel(254,53,15,16,"#9bada2","#d6d4ba",c.contour);
    rect(256,55,11,10,"#496a70");rect(258,57,7,1,"#d6cf9c");rect(258,60,5,1,"#95b8a4");
    rect(260,69,4,4,c.contour);rect(257,73,10,1,"#8c9d90");
    panel(260,82,12,13,"#9aab95","#c2c2a4","#6e827b");
    rect(262,87,8,1,"#798b7c");rect(265,84,3,1,c.paper);
    // Small portable reading lamp: warm reflector, dark joint and solid foot.
    rect(218,65,2,9,"#607874");line(219,66,222,60,"#72847b");
    poly([[221,59],[225,59],[229,63],[220,63]],"#7d9c8f");
    rect(221,63,6,1,"#f0d192");rect(216,73,7,1,"#627d75");
    plant(303,78,1);
    rect(294,85,19,3,"#9a8b79");rect(296,88,2,6,"#828a80");rect(310,88,2,6,"#828a80");
  }

  function foreground() {
    // Cropped foreground equipment anchors the ward's near edge.
    ellipse(2,123,18,3,"#919eaa");
    rect(-4,105,21,3,"#7a858b");rect(0,103,18,2,"#d6c4a7");rect(1,108,2,13,c.contour);rect(14,108,2,13,c.contour);
    rect(-2,116,18,3,"#9aa99f");wheels(0,121);wheels(13,121);
    panel(3,96,5,7,"#d9d9c3",c.white,"#88a399");rect(4,94,3,2,"#608c89");
    panel(9,99,6,4,"#d0a986","#e2c19a","#9c8a75");
    const x=317,y=109;
    plant(x,y,2);
    rect(308,122,14,2,"#906e65");
  }
  // The sliding door opens into the aisle between the archive and consultation desk.
  const entranceX=208, idleX=185, idleY=111;
  function entrance(open) {
    if(!open) {
      panel(199,30,19,50,"#637e78","#e3dec0","#778e82");
      rect(200,78,17,2,"#c6c9b1");
    }
    rect(201,32,15,46,"#597971");
    rect(201,52,15,17,"#7d9783");
    rect(201,69,15,9,"#82948a");
    line(201,77,214,71,"#9aa598");
    g.save();
    g.beginPath();g.rect(201,32,15,46);g.clip();
    const x=201-Math.round(open*15);
    panel(x,32,15,46,"#a3bbab","#d0d8bf","#6b8680");
    panel(x+2,36,11,15,"#95bab1","#dbe3c9","#718e85");
    rect(x+4,38,3,9,"#accac0");rect(x+8,38,2,5,"#c3d7c7");
    rect(x+10,56,3,7,"#6e8681");rect(x+11,57,1,4,"#dddbbe");
    rect(x+2,70,11,5,"#91a99a");
    g.restore();
  }
  wallAndFloor();entrance(0);bedside();archive();consultation();foreground();

  // Each shot has a standing position and the bounds of its actual work surface.
  const shots = {
    intake:   {x:52,  focus:[30,78,13,16]},
    wait:     {x:84,  focus:[89,78,9,9]},
    reread:   {x:74,  focus:[60,78,28,16]},
    list:     {x:136, focus:[113,64,23,17]},
    review:   {x:163, focus:[140,76,24,16]},
    search:   {x:180, focus:[146,45,28,22]},
    guide:    {x:243, focus:[224,28,34,23]},
    denied:   {x:250, focus:[248,48,25,23]},
    decision: {x:250, focus:[248,50,25,23]},
    submit:   {x:274, focus:[247,60,25,23]}
  };

  function clockFace(cx,cy,r,time) {
    ellipse(cx,cy,r,r,c.deep);
    ellipse(cx,cy,r-1,r-1,c.white);
    for (const [dx,dy] of [[0,-1],[1,0],[0,1],[-1,0]]) rect(cx+dx*(r-2),cy+dy*(r-2),1,1,c.metal);
    if(!time) return;
    const minutes=Number(time.slice(14,16));
    const hours=Number(time.slice(11,13))%12;
    function hand(fraction,length,color) {
      const angle=2*Math.PI*fraction;
      line(cx,cy,cx+Math.round(Math.sin(angle)*length),cy-Math.round(Math.cos(angle)*length),color);
    }
    hand((hours+minutes/60)/12,r-4,c.ink);
    hand(minutes/60,r-2,c.jade);
    rect(cx,cy,2,1,c.coral);
  }

  function archiveDrawer(empty,phase) {
    const front=64+Math.round(6*phase);
    poly([[114,60],[130,60],[135,front],[116,front]],c.ink);
    poly([[116,61],[129,61],[132,front-1],[117,front-1]],"#64584d");
    if (!empty) {
      for(let i=0;i<3;i++) {
        const y=62+i*2;
        rect(116+i,y,12,3,["#b38d60","#d7ac70","#ead3a2"][i]);
        rect(117+3*i,y-2,4,2,["#7db0a1","#d08070","#e8c281"][i]);
      }
    }
    panel(115,front,21,6,"#8ca59a","#bac7a8",c.deep);
    rect(120,front+2,9,2,"#5b7473");rect(121,front+2,7,1,c.paper);
  }

  function searchDisplay(view,phase) {
    rect(148,47,24,16,"#264857");
    panel(149,48,22,5,"#bad2bf","#e5edcb",c.teal);
    rect(151,50,8,1,c.deep);
    const scan=Math.round(8*phase);
    ellipse(155+scan,56,4,4,"#f6cf7c");ellipse(155+scan,56,3,3,"#476b72");
    line(158+scan,59,161+scan,62,c.gold,2);
    if(view.outcome==="empty") {
      for (const dx of [-2,0,2]) rect(155+scan+dx,56,1,1,c.pale);
    } else {
      rect(153+scan,54,5,1,c.glow);rect(153+scan,57,4,1,c.mint);
    }
  }

  function guidanceBoard(phase) {
    panel(222,27,37,27,"#bea783","#eed3a4","#887f70");
    rect(224,29,33,22,"#eedfbb");
    rect(227,36,9,5,c.teal);rect(228,37,7,1,c.mint);
    rect(236,38,5,1,c.contour);rect(240,33,1,14,c.contour);
    rect(240,33,5,1,c.contour);rect(240,46,5,1,c.contour);
    panel(245,30,10,6,c.paper,c.white,c.deep);panel(245,43,10,6,c.paper,c.white,c.deep);
    rect(247,32,5,1,c.jade);rect(247,45,5,1,c.jade);
    openBook(223,68);
    rect(237,38,1+Math.round(4*phase),1,c.coral);
  }

  function decisionConsole(view,phase) {
    panel(248,49,25,22,"#9cafa4",c.pale,c.contour);
    rect(250,51,21,16,"#34515b");
    if(view.activity==="denied") {
      // A barred terminal means the attempted time advance has been refused.
      const y=51+Math.round(5*phase);
      rect(249,y,23,7,"#875654");
      for(let x=251;x<=268;x+=6) poly([[x,y+1],[x+3,y+1],[x,y+6],[x-2,y+6]],"#f2ba85");
      rect(255,51,10,2,"#875654");rect(252,53,16,9,"#ae655b");rect(255,62,10,2,"#875654");
      rect(255,56,10,3,c.white);
    } else {
      // The reviewer compares the screening sheet with the available source fields.
      panel(251,52,12,14,c.paper,c.white,c.metal);
      rect(253,54,8,2,c.teal);
      rect(253,58,7,1,c.metal);rect(253,61,5,1,c.metal);
      rect(265,54,4,3,c.glow);rect(265,59,4,3,c.pale);
    }
  }

  function receipt(phase) {
    panel(246,70,22,11,"#819c96",c.pale,c.contour);
    rect(249,72,15,2,c.ink);
    const top=70-Math.round(10*phase);
    panel(251,top,12,73-top,c.white,"#fff8dc","#797a71");
    if(phase>.45) {
      rect(253,top+2,8,1,c.teal);rect(253,top+4,6,1,c.metal);
      line(254,top+7,256,top+9,c.jade);line(256,top+9,259,top+6,c.jade);
    }
    rect(264,76,2,2,c.mint);
  }

  function activeEquipment(view,phase) {
    switch(view.activity) {
      case "wait":
        rect(69,51,15,2,c.deep);
        rect(70,51,3+Math.round(9*phase),1,c.glow);
        break;
      case "reread":
        // Clip the source pocket to the bed rail; the two sheets are in hand.
        panel(71,80,12,6,"#869e97",c.mint,c.deep);
        rect(73,79,3,2,c.teal);rect(77,79,3,2,c.coral);
        break;
      case "list":
        g.save();g.translate(0,4);archiveDrawer(view.outcome==="empty",phase);g.restore();
        break;
      case "review":
        // The opened file is in the clinician’s lap. Its flat sleeve rests on the desk.
        poly([[137,69],[149,68],[154,70],[151,72],[137,72]],"#bc9265");
        rect(138,69,4,1,c.glow);
        break;
      case "search":
        searchDisplay(view,phase);
        break;
      case "guide":
        guidanceBoard(phase);
        break;
      case "denied":
      case "decision":
        decisionConsole(view,phase);
        break;
      case "submit":
        receipt(phase);
        break;
    }
  }
  function frameObject(bounds,denied) {
    const [x,y,w,h]=bounds;
    const color=denied?"#c86358":c.gold;
    for(const [cx,dx] of [[x-2,1],[x+w+1,-1]]) {
      for(const [cy,dy] of [[y-2,1],[y+h+1,-1]]) {
        line(cx,cy,cx+3*dx,cy,color);
        line(cx,cy,cx,cy+3*dy,color);
      }
    }
  }

  // Positions use the doctor's feet as the origin. In profile, positive x is
  // toward the workstation. Each limb specifies elbow/wrist or knee/ankle.
  const poses = {
    idle:     {hip:[0,-13], neck:[0,-25], rearLeg:[-3,-7,-4,-2], leg:[4,-6,5,-2], rearArm:[-5,-16,-5,-11], arm:[6,-16,5,-10]},
    intake:   {hip:[-4,-12], neck:[8,-21], rearLeg:[-5,-7,-8,-2], leg:[6,-7,7,-2], rearArm:[10,-17,12,-13], arm:[13,-18,17,-20]},
    wait:     {hip:[0,-13], neck:[0,-26], rearLeg:[-3,-7,-4,-2], leg:[3,-7,4,-2], rearArm:[-5,-16,5,-21], arm:[7,-16,9,-23]},
    reread:   {hip:[0,-13], neck:[0,-25], rearLeg:[-3,-8,-5,-2], leg:[3,-7,5,-2], rearArm:[-10,-17,-12,-20], arm:[9,-16,13,-19]},
    list:     {hip:[-2,-7], neck:[5,-17], rearLeg:[-8,-3,-12,-4], leg:[7,-11,10,-2], rearArm:[9,-15,12,-21], arm:[13,-17,15,-24]},
    review:   {hip:[-3,-18], neck:[2,-26], rearLeg:[7,-17,4,-4], leg:[12,-14,8,-2], rearArm:[6,-22,9,-19], arm:[9,-20,14,-19]},
    search:   {hip:[-4,-13], neck:[5,-25], rearLeg:[-8,-8,-11,-3], leg:[5,-7,6,-2], rearArm:[-1,-17,3,-15], arm:[11,-20,15,-31]},
    guide:    {hip:[0,-13], neck:[0,-26], rearLeg:[-5,-7,-7,-2], leg:[3,-7,4,-2], rearArm:[-5,-16,3,-16], arm:[8,-28,11,-33]},
    denied:   {hip:[0,-12], neck:[-6,-24], rearLeg:[-8,-7,-9,-2], leg:[7,-6,9,-2], rearArm:[-6,-16,1,-18], arm:[3,-24,8,-29]},
    decision: {hip:[-1,-13], neck:[3,-26], rearLeg:[-5,-8,-6,-2], leg:[4,-7,4,-2], rearArm:[-7,-17,-5,-12], arm:[10,-24,11,-31]},
    submit:   {hip:[-4,-12], neck:[6,-22], rearLeg:[-7,-6,-11,-3], leg:[5,-7,6,-2], rearArm:[11,-21,18,-22], arm:[10,-15,18,-17]}
  };
  const walkingPose = {hip:[0,-13],neck:[0,-25],rearArm:[-4,-17,-5,-13],arm:[5,-18,8,-15]};

  function coatLeg(x,y,joints,rear) {
    const [kneeX,kneeY,ankleX,ankleY]=joints;
    const color=rear?"#465467":"#56767b";
    line(x-1,y,kneeX-1,kneeY,c.ink,4);
    line(kneeX-1,kneeY,ankleX-1,ankleY,c.ink,4);
    line(x,y,kneeX,kneeY,color,2);line(kneeX,kneeY,ankleX,ankleY,color,2);
    rect(ankleX-1,ankleY+1,6,2,c.ink);rect(ankleX+1,ankleY+1,3,1,"#697d82");
  }
  function sleeve(x,y,joints,rear) {
    const [elbowX,elbowY,handX,handY]=joints;
    line(x-1,y,elbowX-1,elbowY,c.contour,4);
    line(elbowX-1,elbowY,handX-1,handY,c.contour,4);
    line(x,y,elbowX,elbowY,rear?"#b8c7ba":c.white,3);
    line(elbowX,elbowY,handX,handY,rear?"#93b0a7":"#d8e4cf",2);
    rect(handX,handY,4,3,c.cheek);rect(handX,handY,3,2,c.skin);
  }
  function clinicianHead(x,y,front,lookingDown) {
    g.save();g.translate(x,y);
    poly([[-6,-8],[-3,-11],[3,-11],[6,-8],[6,-3],[3,0],[-4,-1],[-6,-4]],c.hair);
    rect(-8,-8,4,5,c.ink);rect(-8,-8,3,3,"#785b51");
    rect(-4,-10,7,2,"#71534c");
    if(front) {
      poly([[-4,-7],[4,-7],[5,-3],[3,0],[-2,0],[-5,-3]],c.skin);
      rect(-4,-7,3,1,c.hair);rect(-3,-5,1,1,c.ink);rect(2,-5,1,1,c.ink);
      rect(-1,-2,2,1,c.cheek);
    } else {
      poly([[-2,-8],[4,-8],[5,-6],[5,-4],[7,-3],[5,-2],[4,0],[0,0],[-3,-3]],c.skin);
      rect(-3,-8,4,2,c.hair);rect(-3,-6,2,3,c.cheek);rect(3,lookingDown?-4:-6,2,1,c.ink);
      rect(3,-1,2,1,c.cheek);
    }
    g.restore();
  }
  const uniforms=[
    ["#397576","#83c5ae"], ["#635887","#c5a8d8"], ["#965b45","#e9b481"],
    ["#396a8e","#a1cee2"], ["#914e61","#e7a4ad"], ["#61723e","#b9cc8f"],
    ["#886821","#efc979"], ["#475c82","#a2afda"]
  ];
  let uniform=null;
  function setClinicianIdentity(name) {
    const label=typeof name==="string"?name.trim():"";
    let hash=0;
    for(const ch of label) hash=(Math.imul(31,hash)+ch.codePointAt(0))>>>0;
    uniform=label?uniforms[hash%uniforms.length]:null;
  }
  function coat(pose) {
    const [hx,hy]=pose.hip, [nx,ny]=pose.neck;
    const shape=[[nx-5,ny+1],[nx+4,ny+1],[nx+5,ny+5],[hx+5,hy+4],[hx-6,hy+4],[hx-5,hy-3]];
    poly(shape,c.contour);
    poly([[nx-4,ny+1],[nx,ny+2],[nx+4,ny+2],[hx+4,hy+2],[hx-5,hy+2]],"#e8e8d6");
    poly([[nx-4,ny+2],[nx-2,ny+3],[hx-2,hy+2],[hx-5,hy+2]],"#c1cfc0");
    poly([[nx-3,ny+1],[nx,ny+3],[nx+3,ny+1],[nx+1,ny+7]],uniform?uniform[0]:c.jade);
    rect(hx+1,hy-3,3,2,"#9aafa5");rect(hx+2,hy-4,1,2,c.coral);
    if(uniform) {
      rect(nx+1,ny+5,4,3,uniform[0]);rect(nx+2,ny+6,2,1,uniform[1]);
    }
  }
  function chartSheet(x,y,w,h,tab) {
    panel(x,y,w,h,"#f5e6c4","#ffefce","#695f65");
    rect(x+2,y+2,w-4,2,tab);
    rect(x+2,y+6,w-4,1,"#92a294");
    if(h>10) rect(x+2,y+9,w-5,1,"#abb3a1");
  }
  function poseProp(activity,view,lift) {
    if(view.phase==="request" && activity==="submit") {
      chartSheet(11,-24,12,9,c.teal);
      return;
    }
    switch(activity) {
      case "intake":
        // One upright triage clipboard and the pencil touching its first line.
        panel(11,-24,10,13,"#baa07d","#ddbe94","#615764");
        chartSheet(12,-23,8,11,"#76a5a1");rect(14,-25,4,3,c.deep);
        line(17,-19,22,-23-lift,"#8f5b46",2);
        break;
      case "wait":
        // Folded arms raise a chunky wristwatch to eye level.
        rect(7,-24,5,5,c.deep);rect(8,-23,3,3,c.glow);
        rect(9,-23,1,2,c.ink);rect(10,-22,1,1,c.ink);
        break;
      case "reread":
        if(view.medium==="lab" && view.recordStage==="observation") {
          chartSheet(-13,-24+lift,23,12,c.teal);
          rect(-9,-23+lift,4,6,c.metal);rect(-10,-24+lift,6,2,c.deep);
          rect(-8,-20+lift,2,3,c.coral);
        } else if(view.medium==="lab") {
          panel(-12,-27,24,16,c.deep,"#acb9ad",c.ink);
          for(const y of [-23,-20,-17]) rect(-9,y,17,1,"#92c6b2");
          rect(-9,-20,4,1,c.gold);
        } else if(view.medium==="imaging" && view.recordStage==="observation") {
          panel(-13,-29+lift,23,18,"#596479","#b9bec7",c.deep);
          ellipse(-3,-21+lift,6,6,c.pale);ellipse(-3,-21+lift,3,3,c.deep);
          rect(-2,-19+lift,8,2,c.mint);
        } else if(view.medium==="imaging") {
          chartSheet(-8,-30+lift,18,21,"#9282a8");
          rect(-5,-18+lift,11,2,c.gold);
        } else {
          chartSheet(-14,-26+lift,13,15,"#72a5a0");
          chartSheet(1,-25,13,15,"#ca936e");
        }
        rect(-12,-19+lift,3,2,c.skin);rect(10,-18,3,2,c.skin);
        break;
      case "list":
        if(view.outcome!=="empty") {
          rect(11,-31-lift,13,10,"#776352");rect(12,-30-lift,11,8,"#d5aa6b");
          rect(12,-32-lift,5,3,"#fad68e");rect(14,-27-lift,7,2,c.paper);
        }
        break;
      case "review":
        if(view.outcome==="empty") {
          panel(2,-21,18,7,"#88a7a0",c.pale,c.deep);rect(6,-18,10,1,c.deep);
        } else {
          g.save();g.translate(0,-20);g.scale(1.25,1);openBook(1,0);
          poly([[9,1],[14,-7-lift],[18,-8-lift],[15,0],[10,3]],"#fff1c8");
          g.restore();
        }
        break;
      case "search":
        // Magnifier held near the eye, with a separate handle and a glint in its lens.
        line(15,-27,20,-34,c.ink,3);line(16,-27,20,-33,"#b88762",2);
        ellipse(23,-37-lift,6,6,c.ink);ellipse(23,-37-lift,4,4,"#83c1bb");
        line(20,-38-lift,23,-41-lift,"#dfedd1");rect(23,-36-lift,4,1,"#56939b");
        break;
      case "guide":
        openBook(-4,-17);line(14,-32,12,-51-lift,"#695658",2);
        line(14,-32,12,-51-lift,"#c39165");rect(12,-52-lift,3,2,c.gold);
        break;
      case "denied":
        // Open palm, thumb and separate fingertips remain visible at rest.
        rect(8,-32,6,6,c.cheek);rect(8,-33,5,6,c.skin);
        rect(8,-36+lift,1,4,c.skin);rect(10,-37+lift,1,5,c.skin);rect(12,-36+lift,1,4,c.skin);
        rect(14,-32,1,3,c.skin);rect(13,-30,2,2,c.skin);
        break;
      case "decision":
        // An extended index marks an item on the screening sheet.
        line(12,-30,15,-36+Math.min(1,lift),c.skin,2);
        break;
      case "submit":
        // The leading edge of the signed form slides toward the receiving terminal.
        poly([[13,-24],[24+lift,-28],[28+lift,-26],[17,-21]],"#746d70");
        poly([[13,-25],[24+lift,-29],[28+lift,-27],[17,-22]],"#fff0c9");
        line(18,-25,24+lift,-27,"#77988d");
        break;
    }
  }
  function physician(at,moving,step,view,phase=1,ground=104,facing) {
    const activity=view.activity;
    const pose=moving?walkingPose:poses[activity];
    if(!pose) return;
    const stepUp=moving&&step?1:0;
    const lift=moving?0:Math.round(2*Math.sin(Math.PI*phase));
    g.save();g.translate(at,ground);
    // The decision clock sits to the clinician's right; the printer, binder
    // and archive terminal are approached from their other side.
    const direction=facing ?? (["wait","denied","decision"].includes(activity)?"right":"left");
    if(direction==="left") g.scale(-1,1);
    ellipse(0,2,activity==="list"?12:9,2,"#8f9ba7");
    g.translate(0,-stepUp);
    const [hx,hy]=pose.hip, [nx,ny]=pose.neck;
    const rearLeg=moving?(step?[-4,-8,-6,-2]:[0,-7,2,-2]):pose.rearLeg;
    const nearLeg=moving?(step?[3,-7,5,-2]:[-3,-7,-5,-2]):pose.leg;
    coatLeg(hx-2,hy,rearLeg,true);coatLeg(hx+2,hy,nearLeg,false);
    sleeve(nx-3,ny+3,pose.rearArm,true);
    coat(pose);
    rect(nx-1,ny-2,4,4,c.cheek);
    const checkingWatch=!moving && activity==="wait";
    const front=direction==="front" || (!moving&&activity==="reread");
    clinicianHead(nx+(checkingWatch?lift:0),ny+(checkingWatch?lift:0),front,!moving&&["intake","review","reread","wait"].includes(activity));
    sleeve(nx+2,ny+3,pose.arm,false);
    if(!moving) poseProp(activity,view,lift);
    g.restore();
  }
  const reducedMotion=window.matchMedia("(prefers-reduced-motion: reduce)");
  let nowX=null, nowY=104, request=0, animationVersion=0, sceneState=null;
  function stopAnimation() {
    animationVersion++;
    cancelAnimationFrame(request);
    request=0;
    return animationVersion;
  }
  function background() {
    g=frame.getContext("2d");
    g.drawImage(scenery,0,0);
  }
  function present() {
    screen.imageSmoothingEnabled=false;
    screen.drawImage(frame,0,0,canvas.width,canvas.height);
  }
  function clearInset() {
    const inset=document.getElementById("closeup");
    inset.getContext("2d").clearRect(0,0,inset.width,inset.height);
  }
  function standby() {
    background();
    nowX=idleX;nowY=idleY;
    physician(nowX,false,false,{activity:"idle"},1,nowY,"front");
    present();
  }
  function drawPresence(state,{animate=true}={}) {
    const idle=state==="idle";
    if(idle && sceneState==="idle") {
      if(request && (!animate || reducedMotion.matches)) { stopAnimation();standby(); }
      else if(!request) standby();
      return;
    }
    const enter=idle && sceneState!=="action" && animate && !reducedMotion.matches;
    const version=stopAnimation();
    sceneState=idle?"idle":"empty";
    clearInset();
    canvas.parentElement.style.setProperty("--action-anchor",100*idleX/width+"%");
    if(!idle) {
      nowX=null;nowY=104;
      background();present();
      return;
    }
    if(!enter) { standby();return; }
    const start=performance.now();
    function arrive(time) {
      if(version!==animationVersion) return;
      const t=Math.min(1,Math.max(0,(time-start)/940));
      if(t===1 || reducedMotion.matches) { request=0;standby();return; }
      background();
      const open=Math.min(1,.12+t/.16,(1-t)/.25);
      entrance(open);
      if(t>=.14) {
        // First step through the door toward the viewer, then turn into the aisle.
        const forward=Math.min(1,(t-.14)/.4), turn=Math.min(1,Math.max(0,(t-.54)/.40));
        nowX=Math.round(entranceX+(idleX-entranceX)*turn);
        nowY=Math.round(80+22*forward+(idleY-102)*turn);
        physician(nowX,turn<1,Math.floor((time-start)/105)%2===0,{activity:"idle"},1,nowY,
          turn===0 || turn===1?"front":"left");
      }
      present();
      request=requestAnimationFrame(arrive);
    }
    arrive(start);
  }
  function drawRoom(view) {
    const shot=shots[view.activity];
    if(!shot) return;
    const version=stopAnimation();
    sceneState="action";
    const from=nowX ?? shot.x;
    const fromY=nowY;
    const [focusX,,focusWidth]=shot.focus;
    canvas.parentElement.style.setProperty("--action-anchor", (100*(focusX+focusWidth/2)/width)+"%");
    const move=Math.min(320,Math.hypot(from-shot.x,fromY-104)*4);
    const action=820;
    const start=performance.now();
    function render(time) {
      if(version!==animationVersion) return;
      const elapsed=reducedMotion.matches?move+action:Math.max(0,time-start);
      const t=move?Math.min(1,elapsed/move):1;
      const phase=action?Math.max(0,Math.min(1,(elapsed-move)/action)):1;
      nowX=Math.round(from+(shot.x-from)*t);
      nowY=Math.round(fromY+(104-fromY)*t);
      background();
      // A request can reach its station while the tool is still running.
      // Leave result monitors and the submission receipt untouched until return.
      if(view.phase!=="request") activeEquipment(view,phase);
      frameObject(shot.focus,view.activity==="denied");
      physician(nowX,t<1,t<1 && Math.floor(elapsed/85)%2===0,view,phase,nowY,
        t<1?(shot.x<from?"left":"right"):undefined);
      present();
      window.drawCloseup(view,phase);
      if(elapsed < move+action)request=requestAnimationFrame(render);
      else request=0;
    }
    render(start);
  }
  window.drawRoom=drawRoom;
  window.drawPresence=drawPresence;
  window.setClinicianIdentity=setClinicianIdentity;
})();
