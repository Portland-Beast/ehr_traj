/* Each shot is drawn on a 96 × 56 grid. Props keep their final pose when the
   replay is paused; the brief gesture only shows how a hand gets there. */
(() => {
  "use strict";
  const output = document.getElementById("closeup");
  const sheet = Object.assign(document.createElement("canvas"), {width:96, height:56});
  const pen = sheet.getContext("2d");
  const display = output.getContext("2d");
  const ink="#282b3c", seam="#4b5264", paper="#f6eacb", pageShade="#c9bd9f";
  const sleeve="#e4e9d6", cuff="#a7beb4", skin="#edb389", knuckle="#c98169";
  const gold="#f4c66c", sage="#86c9ad", teal="#438d87", red="#e88577";

  function box(x,y,w,h,color) {
    pen.fillStyle=color;
    pen.fillRect(Math.round(x),Math.round(y),w,h);
  }
  function line(x,y,ex,ey,color,weight=1) {
    x=Math.round(x); y=Math.round(y); ex=Math.round(ex); ey=Math.round(ey);
    const dx=Math.abs(ex-x),sx=x<ex?1:-1,dy=-Math.abs(ey-y),sy=y<ey?1:-1;
    let error=dx+dy;
    for (;;) {
      box(x,y,weight,weight,color);
      if (x===ex && y===ey) break;
      const twice=2*error;
      if (twice>=dy) {error+=dy;x+=sx;}
      if (twice<=dx) {error+=dx;y+=sy;}
    }
  }
  function shape(points,color) {
    // Scanline fill preserves the stair-stepped edge even on diagonal fingers.
    const ys=points.map(p=>p[1]);
    for (let y=Math.min(...ys); y<Math.max(...ys); y++) {
      const crossings=[];
      for(let i=0;i<points.length;i++) {
        const [x1,y1]=points[i], [x2,y2]=points[(i+1)%points.length];
        if ((y1<=y+.5 && y2>y+.5)||(y2<=y+.5 && y1>y+.5))
          crossings.push(x1+(y+.5-y1)*(x2-x1)/(y2-y1));
      }
      crossings.sort((a,b)=>a-b);
      for (let i=0;i+1<crossings.length;i+=2) {
        const left=Math.ceil(crossings[i]-.5);
        box(left,y,Math.ceil(crossings[i+1]-.5)-left,1,color);
      }
    }
  }
  function oval(x,y,rx,ry,color) {
    for(let d=-ry;d<=ry;d++){
      const edge=Math.round(rx*Math.sqrt(Math.max(0,1-d*d/((ry+.25)**2))));
      box(x-edge,y+d,2*edge+1,1,color);
    }
  }
  function bevel(x,y,w,h,face,light,edge) {
    box(x,y,w,h,edge);box(x+1,y+1,w-2,h-2,face);
    box(x+1,y+1,w-2,1,light);box(x+1,y+1,1,h-2,light);
  }
  function strokes(x,y,widths,color,spacing=3) {
    widths.forEach((w,i)=>box(x,y+i*spacing,w,1,color));
  }
  function backdrop(wall,bench,grain) {
    box(0,0,96,56,wall);
    shape([[0,0],[36,0],[8,56],[0,56]],bench);
    shape([[65,0],[71,0],[44,56],[38,56]],bench);
    for (const [x,y,w] of [[2,8,15],[72,12,19],[5,42,15],[75,48,21],[29,3,8]])
      box(x,y,w,1,grain);
  }
  // Side of a right hand entering from the lower right; the extended index
  // stays on the chosen line, while three curled fingers suggest the grip.
  function fingertip(x,y) {
    pen.save();pen.translate(x,y);
    shape([[0,1],[3,-1],[13,4],[13,2],[16,1],[21,4],[24,8],[28,9],[23,18],[16,16],[11,15],[7,12],[9,10],[-1,4]],ink);
    shape([[1,1],[4,1],[14,6],[15,3],[18,3],[21,5],[23,9],[27,10],[22,16],[15,14],[8,11],[10,9],[1,4]],skin);
    line(11,7,16,9,knuckle);line(15,7,19,9,knuckle);box(1,2,3,1,"#f7cba4");
    shape([[23,12],[28,7],[37,12],[31,22],[21,17]],cuff);
    shape([[29,8],[45,17],[44,28],[28,22],[24,17]],sleeve);
    pen.restore();
  }
  function intake(view,p) {
    backdrop("#506b70","#597776","#75908a");
    // The bedside rail sits behind the single clipped admission sheet.
    box(0,28,96,4,"#374f59");box(0,28,96,1,"#8ba79a");box(83,30,3,24,"#698583");
    pen.save();pen.translate(0,Math.round(2*(1-p)));
    shape([[22,8],[64,3],[71,48],[28,55]],"#3f535a");
    shape([[18,7],[62,2],[69,48],[24,54]],ink);
    shape([[19,8],[61,4],[67,47],[25,52]],"#b57f57");
    shape([[23,11],[58,7],[63,44],[28,49]],paper);
    shape([[33,7],[36,6],[36,4],[44,3],[45,6],[51,5],[51,10],[34,12]],seam);
    box(38,5,5,2,"#b4c5b6");line(35,9,49,7,"#d3d6bd");
    line(29,17,46,15,teal,2);line(29,22,52,19,"#a3aaa0");
    line(29,26,51,23,"#b9b6a0");
    shape([[33,33],[35,31],[37,32],[38,31],[40,31],[42,33],[41,35],[37,39],[33,36]],teal);
    line(45,33,55,32,"#9ba793");line(45,36,52,35,"#b9b6a0");
    line(33,42,46,40,"#acb09d");pen.restore();
    // The thumb wraps round the board; the reader is holding an existing chart.
    shape([[0,55],[0,48],[13,39],[18,32],[22,31],[24,34],[20,40],[26,39],[28,42],[24,49],[18,51],[10,56]],ink);
    shape([[4,54],[4,48],[15,39],[19,33],[22,33],[22,35],[18,42],[24,40],[26,42],[22,47],[16,49],[10,55]],skin);
    shape([[0,47],[5,44],[12,49],[10,55],[0,56]],cuff);
    shape([[0,47],[3,46],[9,52],[7,56],[0,56]],sleeve);
  }
  function wait(view,p) {
    backdrop("#596c71","#647c7b","#7d9088");
    // Diagonal arm and strap make the watch recognisable even at thumbnail size.
    shape([[-5,55],[7,33],[54,13],[75,5],[85,8],[85,13],[78,18],[90,15],[96,19],[90,26],[58,39],[18,59]],ink);
    shape([[0,53],[10,34],[57,15],[75,7],[82,9],[82,12],[71,20],[90,17],[94,20],[88,24],[58,37],[16,56]],skin);
    line(58,31,77,24,knuckle,2);line(73,16,78,13,"#edc59b");
    shape([[0,31],[16,28],[30,48],[21,57],[0,57]],cuff);
    shape([[0,31],[12,29],[25,49],[18,56],[0,56]],sleeve);
    shape([[27,19],[37,14],[55,39],[45,45]],ink);
    shape([[29,19],[36,16],[53,39],[46,42]],"#775646");
    line(32,19,35,18,"#c28d60");line(46,38,50,36,"#c28d60");
    oval(43,28,16,15,ink);oval(43,27,15,14,"#ab8d63");oval(43,26,13,12,"#fff0c8");
    [[43,16],[52,26],[43,35],[33,26]].forEach(([x,y])=>box(x,y,2,2,"#626a66"));
    // The real encounter clock is relative. Use a progress arrow on the dial.
    line(36,27,49,27,teal,2);line(45,23,49,27,teal,2);line(45,31,49,27,teal,2);
    box(42,25,3,3,"#aa7654");box(58,24,3,5,gold);
  }
  function reread(view,p) {
    backdrop("#695e65","#7b6f6c","#907f75");
    shape([[6,11],[43,7],[48,46],[10,51]],ink);
    shape([[6,9],[42,6],[47,43],[10,48]],"#ddd6b7");
    line(12,15,30,13,teal,2);line(13,21,35,19,"#9ba793");line(13,25,34,23,"#9ba793");
    line(14,29,29,27,"#9ba793");line(14,35,34,33,"#b49573",2);
    const slide=Math.round((1-p)*4);
    pen.save();pen.translate(slide,0);
    shape([[48,5],[85,12],[78,51],[39,44]],ink);
    shape([[48,4],[84,10],[77,48],[40,42]],paper);
    line(53,12,72,15,"#bd7965",2);line(51,18,76,22,"#99a396");line(50,22,70,25,"#99a396");
    line(48,29,69,32,"#d9b86a",3);line(49,29,66,32,"#85734d");
    line(47,37,61,39,"#a5a38c");pen.restore();
    pen.save();pen.translate(29,31);pen.scale(-1,1);fingertip(0,0);pen.restore();
    fingertip(64,29);
  }
  // Illustrate the type of source being read. The symbols contain no patient
  // values, scan pixels, or claims about a procedure taking place.
  function labSlip() {
    backdrop("#47646a","#55787a","#74958d");
    bevel(11,6,72,43,paper,"#fff2d2","#665f60");
    box(15,10,27,35,"#d1e1ce");
    bevel(23,13,11,6,"#6d7891","#9ca8b4",ink);
    bevel(25,19,7,16,"#d4e8df","#fff6da",seam);
    box(26,28,5,8,"#b8726a");box(27,36,3,2,seam);
    box(46,12,28,3,teal);strokes(46,19,[18,25,21],"#9ba795",4);
    for(let x=47;x<73;x+=4){box(x,34,1,7,ink);box(x+2,34,x%3===0?2:1,7,seam);}
    fingertip(64,37);
  }
  function labLedger(view,p) {
    backdrop("#446267","#527477","#6d918f");
    bevel(6,4,82,44,"#647c7c","#a2afa0",ink);
    box(10,8,73,34,"#264953");box(14,12,31,3,sage);
    for (const y of [19,26,33]) {
      box(14,y,64,1,"#487079");box(38,y,1,6,"#487079");box(60,y,1,6,"#487079");
    }
    box(13,23,3,8,gold);box(18,28,13,2,paper);box(43,28,9,2,paper);
    box(65,28,7,2,paper);box(34,49,25,3,seam);box(27,52,39,2,ink);
    fingertip(55+Math.round((1-p)*4),30);
  }
  function scanIndex() {
    backdrop("#59566e","#6b6780","#848090");
    bevel(12,5,68,47,"#c5bfd0",paper,ink);
    bevel(15,8,47,39,"#5e637d","#a9a8bb",seam);
    oval(36,26,16,15,"#dbdace");oval(36,25,12,11,"#aaaec0");
    oval(36,25,8,8,"#414c66");box(35,29,16,3,paper);
    shape([[39,32],[51,32],[57,38],[42,38]],"#afbfb8");
    box(19,41,22,2,"#b9bac6");strokes(65,13,[10,8,10,7],"#858399",5);
    box(65,37,10,3,"#9b88ae");fingertip(61,39);
  }
  function scanReport(view,p) {
    backdrop("#615b6f","#756e7d","#938698");
    bevel(17,7,51,43,"#b7abc0","#d5cbcd",ink);
    bevel(21,4,51,43,paper,"#fff3db","#7b7282");
    box(21,4,5,42,"#897499");box(31,10,27,3,"#756485");
    strokes(31,17,[34,28,32],"#a8aa99",3);
    box(29,28,37,7,"#eed59a");strokes(32,30,[24,19],"#947c60",2);
    strokes(31,39,[23],"#a8aa99");fingertip(51+Math.round((1-p)*4),32);
  }
  function list(view,p) {
    backdrop("#44565b","#4c6467","#60787a");
    // Cabinet front, cavity, upward-facing file pockets and a brass label pull.
    bevel(9,2,74,48,"#7c9a8b","#c3c9a8","#334751");
    bevel(13,4,66,9,"#a3b3a0","#d0d1ac","#546f68");bevel(37,6,17,5,"#b49a72",gold,"#6e796c");
    box(14,15,63,21,"#304652");box(16,16,59,2,"#526e6c");
    const d=Math.round(4*p);
    shape([[16,18],[73,18],[82,36+d],[10,36+d]],"#b09d7b");
    shape([[18,20],[71,20],[76,33+d],[16,33+d]],"#4a5b59");
    if(view.outcome!=="empty") {
      for (let i=0;i<3;i++) {
        const y=20+i*4,tab=21+i*15;
        shape([[16,y+3],[tab,y+3],[tab+1,y],[tab+11,y],[tab+13,y+2],[72,y+2],[75,y+8],[14,y+8]],i===1?"#d8b580":"#edd4a0");
        line(tab+3,y+1,tab+8,y+1,i===1?"#795f54":"#8e896d");
        box(21,y+5,44,1,"#b79c79");
      }
    } else {
      line(22,29,65,29,"#789083");line(20,32,69,32,"#62776d");
    }
    bevel(9,32+d,74,13,"#769889","#bac4a3","#334a50");
    bevel(33,35+d,25,6,"#b39468","#ead09a","#536c62");box(37,37+d,17,2,"#4f5a55");
    fingertip(53,37+d);
  }
  function review(view,p) {
    backdrop("#6c615d","#81716a","#948274");
    // A manila dossier opens sideways. An empty sleeve has neither document
    // ink nor tabs that could imply a finding.
    shape([[8,17],[30,10],[38,13],[65,9],[88,37],[66,47],[32,51],[7,45]],ink);
    shape([[8,14],[27,9],[34,13],[62,8],[85,35],[62,44],[31,48],[7,42]],"#d2a56c");
    shape([[9,17],[30,12],[38,19],[33,43],[11,40]],"#e8bc7b");
    line(14,35,30,39,"#a77c58");line(35,18,32,44,"#a37954");
    if(view.outcome==="empty") {
      shape([[38,22],[74,15],[79,35],[38,42]],"#c59863");
      line(40,28,75,21,"#ac7c54");
      line(42,35,54,33,"#dfb77c");
    } else {
      shape([[37,17],[67,9],[79,33],[42,42]],pageShade);
      shape([[37,15],[65,7],[77,30],[42,39]],paper);
      line(43,19,60,14,teal,2);line(45,24,66,18,"#a3a794");line(47,28,66,23,"#aaa992");
      // Curl and reverse of the raised, partly turned leaf.
      const lift=Math.round((1-p)*5);
      shape([[37,15],[40,10-lift],[50,4],[59,4],[54,10],[50,15],[45,25],[41,35]],"#fff2d2");
      line(40,16,45,25,"#c6bfa5");line(45,25,42,35,"#afa994");
      line(44,12,50,9,"#cfc4a0");line(46,15,50,13,"#cfc4a0");
      if(view.outcome==="unrelated") box(63,29,7,3,"#9eae9e");
    }
    fingertip(66,29);
  }
  function search(view,p) {
    backdrop("#354d58","#3e6269","#547b7c");
    bevel(4,3,85,43,"#506c71","#899d91",ink);box(7,6,79,34,"#254952");
    box(10,9,70,3,"#4b797e");box(11,10,8,1,"#97baac");
    strokes(12,17,[20,25,16,28,21], "#548387",4);
    strokes(59,17,[20,15,19,10,16], "#70958b",4);
    const x=42+Math.round(5*p);
    line(x+10,32,x+27,48,ink,5);line(x+12,34,x+26,47,"#b68962",3);
    oval(x+1,24,16,16,ink);oval(x,22,16,15,"#ba925f");oval(x,21,14,13,gold);oval(x,22,12,11,"#345c66");
    line(x-8,16,x-4,13,"#9bc2bb",2);
    if(view.outcome==="empty") {
      for (const dx of [-6,0,6]) box(x+dx,22,2,2,"#a0b3ab");
    } else {
      strokes(x-6,18,[12,9,10],sage,3);
    }
    fingertip(x+17,37);
  }
  function guide(view,p) {
    backdrop("#57586d","#676779","#85818a");
    // Bound guideline volume, ribbon bookmark and the two branches of a printed chart.
    shape([[6,12],[27,7],[46,10],[64,5],[87,9],[86,45],[60,45],[46,49],[27,46],[6,48]],ink);
    shape([[6,10],[27,6],[46,9],[65,4],[87,8],[86,43],[61,43],[46,47],[26,44],[7,46]],"#806d91");
    shape([[9,11],[27,7],[45,11],[45,42],[27,40],[10,43]],"#e2d3ad");
    shape([[46,11],[64,6],[83,10],[82,40],[63,40],[46,44]],paper);
    line(44,12,44,41,"#b7a782",2);line(47,13,47,40,"#fff3d5");
    box(15,14,17,3,teal); strokes(15,21,[21,18,21,11],"#aca994",3);
    shape([[28,36],[32,35],[33,48],[30,46],[28,49]],"#ce826e");
    bevel(59,12,15,6,"#9abaaa","#b8d1b1","#6a8781");
    line(66,18,66,22,"#61777a");line(55,22,75,22,"#61777a");
    line(55,22,55,26,"#61777a");line(75,22,75,26,"#61777a");
    bevel(50,26,12,7,"#e6c577","#f9dc94","#a78c67");bevel(69,26,12,7,"#91b8ae","#bdd4bb","#759d98");
    fingertip(65+Math.round(3*(1-p)),22);
  }
  function denied(view,p) {
    backdrop("#554852","#694e57","#795f64");
    bevel(5,35,86,13,"#665f6b","#8c8490",ink);
    box(9,39,74,4,"#494751");
    for(const x of [15,27,39,51,63,75]) box(x,38,1,6,"#ae9ba0");
    // A striped stop arm blocks the slider. Its silhouette is independent of colour.
    box(57,13,5,28,ink);box(58,14,2,26,"#ab8f85");
    shape([[52,5],[65,5],[72,12],[72,23],[65,30],[52,30],[45,23],[45,12]],ink);
    shape([[53,6],[64,6],[70,12],[70,22],[64,28],[53,28],[47,22],[47,12]],"#f4c3a1");
    shape([[54,8],[63,8],[68,13],[68,21],[63,26],[54,26],[49,21],[49,13]],"#ba605d");
    box(52,15,13,4,"#ffddbd");
    bevel(42,32,41,6,"#d37d6a","#edaa87","#694d58");
    for(const x of [45,55,65,75])shape([[x,33],[x+4,33],[x+1,37],[x-3,37]],"#f5c888");
    // An open palm in profile comes up in front of the blocked control.
    const lift=Math.round(3*(1-p));
    pen.save();pen.translate(0,lift);
    shape([[11,56],[13,46],[12,36],[12,26],[15,24],[18,26],[19,29],[17,19],[19,17],[22,19],[24,25],[23,17],[26,15],[29,18],[31,25],[31,20],[34,19],[37,23],[38,32],[36,41],[31,46],[31,54]],ink);
    shape([[15,48],[15,38],[14,28],[16,27],[19,34],[21,34],[19,20],[21,20],[25,31],[27,30],[25,18],[27,17],[31,28],[33,29],[33,22],[35,22],[37,31],[35,40],[30,45],[29,51]],skin);
    line(21,37,26,35,knuckle);line(26,35,31,37,knuckle);
    shape([[11,49],[31,44],[34,50],[13,56]],cuff);shape([[10,53],[32,48],[36,56],[9,56]],sleeve);
    pen.restore();
  }
  function decision(view,p) {
    // A retrospective screening sheet and its index tabs; there is no clinical clock or order.
    backdrop("#565366","#666277","#85818a");
    bevel(9,6,59,44,"#ae916e","#dfbd8a",ink);
    bevel(12,8,52,38,paper,"#fff6dd",pageShade);
    box(17,13,24,3,teal);
    for (const y of [21,28,35]) {
      bevel(17,y,5,5,"#dedbc1",sleeve,"#7e9188");
      strokes(26,y+1,[21,14],"#a3aa99",2);
    }
    bevel(58,14,23,28,"#e0cfab",paper,"#8d7a66");
    box(60,12,9,3,gold);box(61,19,15,2,"#a87c5d");
    strokes(61,25,[15,11,13],"#aaa28e",4);
    fingertip(44+Math.round(3*(1-p)),28);
  }
  function submit(view,p) {
    backdrop("#5a666b","#6c7978","#84938a");
    // Near hand inserts a form on the left; the separate serrated slip is the receipt.
    shape([[35,15],[45,7],[78,7],[86,14],[86,44],[36,47],[29,40]],ink);
    shape([[36,15],[45,9],[77,9],[83,15],[82,41],[38,44],[31,39]],"#879996");
    shape([[38,15],[46,11],[75,11],[80,15],[77,22],[35,22]],"#bcc7b5");
    box(45,13,28,4,"#525f65");box(36,26,45,3,"#697b7c");
    bevel(52,31,25,5,"#505f65","#6d8580",ink);box(38,25,8,2,sage);
    const extension=Math.round(4*p);
    pen.save();pen.translate(0,extension-4);
    shape([[54,33],[74,33],[76,45],[74,44],[72,46],[69,45],[66,47],[63,46],[60,48],[57,47]],"#f4e8cb");
    line(58,39,61,42,teal,2);line(61,42,69,36,teal,2);pen.restore();
    shape([[6,13],[31,10],[49,18],[26,30],[5,22]],"#afac99");
    shape([[5,11],[32,9],[50,16],[26,27],[5,20]],paper);
    line(12,14,25,12,teal);line(15,18,30,15,"#a1aa95");line(19,20,31,17,"#aeb19c");
    shape([[0,20],[8,17],[15,17],[20,19],[20,22],[15,23],[24,24],[20,28],[13,30],[6,31],[0,37]],ink);
    shape([[0,22],[8,19],[15,19],[18,20],[16,22],[11,23],[21,25],[18,27],[10,29],[3,32],[0,34]],skin);
    shape([[0,29],[5,28],[10,34],[1,42],[0,41]],cuff);shape([[0,32],[3,31],[7,36],[0,42]],sleeve);
  }
  const shots={intake,wait,reread,list,review,search,guide,denied,decision,submit};
  const clinicalForms = {lab:{observation:labSlip,report:labLedger},imaging:{observation:scanIndex,report:scanReport}};
  function requestShot(view,p) {
    const reach=Math.round(4*p);
    switch(view.activity) {
      case "search":
        backdrop("#425866","#52727a","#698a90");
        bevel(7,6,79,39,"#587477","#9ab1a4",ink);
        bevel(12,12,67,17,"#264c57","#86aaa3",seam);
        oval(21,19,4,4,sage);oval(21,19,2,2,"#264c57");line(24,22,27,25,sage,2);
        box(32,16,1,8,paper);strokes(15,34,[32,21],"#708b86",3);fingertip(54+reach,36);
        break;
      case "list":
      case "review":
        backdrop("#526865","#607a71","#829587");
        bevel(9,5,76,44,"#76988a","#bdc8ac",ink);
        for(const y of [9,27]) {
          bevel(14,y,66,15,"#90a994","#d0cfb1",seam);
          bevel(37,y+4,20,6,"#ad956c",gold,seam);box(40,y+6,14,2,ink);
        }
        fingertip(50,34+reach);
        break;
      case "guide":
        backdrop("#625e73","#777084","#938598");
        bevel(17,6,54,45,"#806b90","#ae9fba",ink);box(20,8,5,39,"#66576f");
        box(32,17,29,4,"#ead39b");box(36,25,20,2,"#bba4c5");box(55,43,6,10,red);fingertip(62,33+reach);
        break;
      case "submit":
        backdrop("#526868","#647b75","#8a9b86");
        bevel(52,10,35,32,"#9aa99c","#d0d4b6",ink);box(56,20,27,5,"#425763");
        bevel(13+reach,22,39,21,paper,"#fff4d5",pageShade);box(19+reach,27,17,2,teal);fingertip(26+reach,38);
        break;
      case "wait":
      case "decision":
        wait({},p);
        break;
      default:
        backdrop("#546d71","#667d7b","#8d9b8e");
        bevel(18,6,53,44,"#b59772","#e0be8c",ink);bevel(22,9,46,36,"#d9c797",paper,"#968b71");
        box(35,5,18,6,seam);box(36,7,16,2,"#bac6b6");box(28,19,25,4,teal);
        fingertip(51+reach,31);
    }
  }
  window.drawCloseup=(view,phase=1)=>{
    const render = view.phase==="request" ? requestShot : (clinicalForms[view.medium]?.[view.recordStage] || shots[view.activity]);
    render(view,Math.max(0,Math.min(1,phase)));
    display.imageSmoothingEnabled=false;
    display.drawImage(sheet,0,0,output.width,output.height);
  };
})();
