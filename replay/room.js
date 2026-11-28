/* Pixel scene drawn at native resolution; playback supplies the selected tool. */
(() => {
  const canvas = document.getElementById("room");
  const ctx = canvas.getContext("2d");
  const wall = document.createElement("canvas");
  wall.width = canvas.width; wall.height = canvas.height;
  const bg = wall.getContext("2d");
  function rect(g,x,y,w,h,c) {g.fillStyle=c;g.fillRect(Math.round(x),Math.round(y),w,h);}
  function paint(x,y,w,h,c) {rect(bg,x,y,w,h,c);}
  function stripe(x,y,w,h,base,shine) {paint(x,y,w,h,base);paint(x,y,w,1,shine);}
  function windowBay(x) {
    paint(x,23,40,31,"#849f98");paint(x+2,25,36,25,"#e4e6c9");paint(x+4,27,32,21,"#96c6ce");
    for(let i=0;i<4;i++) {paint(x+4,28+i*4,32,1,"#c7e5dc");}
    paint(x+18,26,2,23,"#e8eee3");paint(x+3,48,34,2,"#d5e5d7");stripe(x-1,52,42,3,"#87988b","#edf0d9");
  }
  function caster(x,y) {paint(x,y,5,3,"#45595b");paint(x+1,y+1,3,1,"#8a9c94");}
  paint(0,0,320,152,"#dfdfc9");paint(0,0,320,7,"#a0b6af");stripe(0,7,320,5,"#bac9bb","#e6e9d7");
  paint(0,56,320,24,"#a7c8ba");stripe(0,57,320,4,"#779990","#d1e0ca");paint(0,78,320,4,"#5d827c");
  for (const x of [41,191]) {paint(x,9,54,3,"#96a397");stripe(x+2,12,50,4,"#fff2ca","#fffbed");}
  windowBay(16);windowBay(62);
  paint(127,20,40,62,"#708c86");paint(130,22,34,59,"#b9c8b7");paint(132,23,29,57,"#ced6bf");
  paint(137,29,18,23,"#879f99");paint(139,31,14,19,"#8fb8ba");paint(142,33,3,13,"#b1d4d0");paint(156,57,4,2,"#6d817b");
  paint(137,15,18,6,"#4e7772");paint(141,17,10,2,"#b9dbb8");
  paint(0,82,320,70,"#a8b5a5");
  const floorRows=[83,92,105,123,148];
  floorRows.forEach((y,i) => {
    const next=floorRows[i+1]||153;paint(0,y,320,next-y-1,i%2?"#bcc5af":"#c4cbb5");
    const step=29+i*8;for(let x=-(i%2)*15;x<320;x+=step){paint(x,y,1,next-y-1,"#a5b39f");}
  });
  // Records cabinet, workstation and the clinical guidance shelf.
  paint(4,63,23,31,"#738b87");paint(6,65,20,27,"#9aaea0");
  for(let yy=67;yy<91;yy+=8){stripe(7,yy,17,6,"#aebfaf","#d5d9c2");paint(13,yy+2,5,1,"#617c75");}
  paint(31,68,68,4,"#526d65");stripe(30,66,70,3,"#a98a62","#d1b88c");
  paint(34,72,4,18,"#6f7e6c");paint(92,72,4,18,"#6f7e6c");paint(74,72,16,14,"#8e9e8c");
  stripe(74,77,16,4,"#9da996","#bdc6aa");paint(80,73,4,1,"#536f69");
  paint(44,40,31,21,"#405d5c");paint(46,42,27,16,"#7caa9e");paint(48,44,23,12,"#325a58");
  for(let i=0;i<3;i++){paint(50,46+i*3,13-i*2,1,"#9bd0b4");}paint(57,61,4,4,"#526d67");paint(52,64,14,2,"#42605b");paint(48,66,20,1,"#c7ceba");
  paint(81,56,8,9,"#b99c73");paint(83,51,2,7,"#597f6e");paint(85,49,3,8,"#8aaf82");paint(88,52,2,6,"#628b71");
  paint(106,35,15,33,"#80978c");paint(108,37,11,29,"#e2dec4");
  for(let i=0;i<3;i++){paint(109+i*3,41+i%2,2,10-i%2,"#729e9b");paint(109+i*3,57,2,6,"#af8b59");}
  paint(106,52,15,2,"#83978a");
  // Ceiling track, folded curtain, wall oxygen and the observation bed.
  stripe(183,18,125,3,"#879c90","#e9ebd7");for(let x=188;x<207;x+=4){paint(x,21,1,5,"#657b73");}
  paint(186,25,20,44,"#94b1a9");for(let x=186;x<207;x+=4){paint(x,25,2,44-(x%3),"#bad2bc");}
  paint(218,43,54,7,"#9caaa1");stripe(219,44,52,4,"#d8dcc6","#ebecd8");
  for(let i=0;i<3;i++){paint(225+i*12,45,3,3,i===1?"#bf835e":"#6e9a92");}
  paint(273,36,19,15,"#51716f");paint(275,38,15,10,"#294f51");
  for(const [x,y] of [[277,44],[278,44],[279,42],[280,40],[281,45],[282,44],[283,44],[284,42],[285,43],[286,43]])paint(x,y,1,1,"#a7cd97");
  paint(281,51,2,9,"#7d9288");paint(219,73,82,6,"#718d87");stripe(218,69,84,6,"#90b4ab","#dbe4d0");
  paint(224,78,4,13,"#82998e");paint(294,78,4,13,"#82998e");caster(223,90);caster(293,90);
  paint(222,59,63,11,"#c4cdb7");paint(228,54,29,9,"#5e9b98");paint(227,58,46,11,"#78b5a7");
  paint(230,59,39,2,"#94c5ae");paint(250,64,12,2,"#609c96");paint(273,55,20,13,"#e8e6cd");
  paint(276,53,12,8,"#9a775d");paint(279,55,10,9,"#cfaa83");paint(280,58,2,1,"#6d614f");
  paint(217,57,3,16,"#85a29a");paint(300,54,3,19,"#73968f");stripe(220,66,80,2,"#668b85","#bad0bd");
  paint(309,48,2,41,"#91a79c");paint(304,48,11,2,"#728d84");paint(305,50,5,9,"#b4d4c9");paint(307,60,1,14,"#859f94");paint(305,89,10,2,"#6c847d");
  // Wall clock, red emergency cross and a foreground supply trolley.
  paint(171,26,13,13,"#65857d");paint(173,28,9,9,"#eeeccf");paint(177,29,1,5,"#556f67");paint(177,33,4,1,"#556f67");
  paint(114,18,3,9,"#b56650");paint(111,21,9,3,"#b56650");
  paint(9,104,29,3,"#6e8177");stripe(8,102,31,3,"#a99473","#d5c5a2");paint(11,106,3,14,"#86978a");paint(34,106,3,14,"#86978a");
  stripe(10,114,28,4,"#8b9c8c","#c5ccae");caster(10,120);caster(33,120);
  paint(13,96,7,6,"#d3d9c2");paint(14,94,5,2,"#69968f");paint(24,97,9,5,"#b58969");

  let x=183, from=x, to=x, start=0, token=0;
  function doctor(g,at,walking) {
    const y=103+(walking?1:0), k=(dx,dy,w,h,c)=>rect(g,at+dx,y+dy,w,h,c);
    k(-8,0,15,2,"#8fa394");k(-4,-9,3,8,"#36585b");k(1,-9,3,8,"#416366");
    k(-5,-1,5,2,"#354d50");k(1,-1+(walking?1:0),5,2,"#354d50");
    k(-5,-20,10,13,"#dbe3ce");k(-6,-18,3,9,"#bad1c0");k(4,-18,3,9,"#c4d7c8");
    k(-6,-10,3,3,"#c49b77");k(4,-10,3,3,"#d2ac85");k(-2,-19,4,9,"#5c9892");
    k(-4,-15,2,4,"#496f6b");k(2,-15,2,3,"#496f6b");k(3,-12,2,2,"#54736e");
    k(-4,-29,8,8,"#725c4f");k(-3,-27,8,8,"#d6ae87");k(-4,-29,8,3,"#60544b");
    k(-4,-26,2,3,"#6e5c4e");k(3,-24,1,1,"#4d5249");k(1,-20,2,2,"#bf9372");
  }
  function draw(tool,status) {
    const goal=({read_current:68,list_history:57,search_history:61,lookup_guidance:114,advance_time:175,submit_answer:72})[tool]||180;
    from=x;to=goal;start=performance.now();const generation=++token;
    const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
    function frame(now) {
      if(generation!==token)return;
      const part=reduced?1:Math.min(1,(now-start)/480);
      x=Math.round(from+(to-from)*part);ctx.drawImage(wall,0,0);
      doctor(ctx,x,part<1 && Math.floor(part*6)%2===1);
      if(status==="denied")rect(ctx,173,27,9,2,"#bd795c");
      if(part<1)requestAnimationFrame(frame);
    }
    frame(start);
  }
  window.drawRoom=draw;
})();
