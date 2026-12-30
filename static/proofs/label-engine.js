/* label-engine.js: the label engine, with no knowledge of the page. A spec goes in; the drawing and the encoding come out.

   The encoding, barcode, text fitting and drawing code is the prototype's (docs/proofs/Label_Spec_Builder.html), moved here
   as it was, because the drawing must match what prints. Don't tidy its numbers: tests/label_engine_test.js compares
   every standard layout with a saved drawing.

   In the browser this is window.LabelEngine; under Node (tests) it is module.exports. */
(function(root,make){const E=make();if(typeof module==="object"&&module.exports)module.exports=E;else root.LabelEngine=E})(typeof self!=="undefined"?self:this,function(){
"use strict";
/* the QR library (qr.js) is loaded only when a label uses a QR code */
let QR=null;
const setQr=lib=>{QR=lib},qrLib=()=>QR;

const EPC_VEC={"tm": {"vb": [2, 2, 91, 91], "inner": "<rect x=\"2\" y=\"2\" width=\"91\" height=\"91\" fill=\"#fff\"/><rect x=\"3.5\" y=\"3.5\" width=\"88\" height=\"88\" fill=\"none\" stroke=\"#000\" stroke-width=\"3\"/><path fill-rule=\"evenodd\" d=\"M31.43 81.25C30.30 81.14 30.38 81.23 27.64 76.56C26.11 73.97 24.92 71.90 24.13 70.50C23.23 68.91 21.95 66.67 21.19 65.38C19.76 62.94 19.04 61.69 18.29 60.38C17.10 58.29 16.01 56.38 15.50 55.50C15.24 55.05 14.68 54.07 14.24 53.31C13.81 52.56 13.21 51.52 12.92 51.00C12.29 49.92 12.26 49.73 12.68 49.31C13.17 48.82 33.50 48.83 36.42 49.32C42.31 50.31 46.37 52.29 49.97 55.90C53.04 58.99 54.12 61.06 54.12 63.82C54.12 66.08 53.64 67.07 51.93 68.25C49.32 70.05 45.58 70.86 39.80 70.87C36.89 70.88 36.66 71.04 37.54 72.50C37.77 72.88 38.35 73.86 38.84 74.69C39.32 75.51 39.88 76.46 40.07 76.80C42.27 80.49 42.38 80.79 41.72 81.14C41.45 81.29 32.71 81.38 31.43 81.25ZM64.56 70.70C61.68 69.76 58.66 66.37 56.80 62.00C56.43 61.12 56.12 60.33 56.12 60.25C56.12 60.17 55.93 59.53 55.69 58.83C55.45 58.13 55.20 57.23 55.14 56.81C55.07 56.40 54.86 55.27 54.67 54.31C54.07 51.29 54.14 46.11 54.84 42.06C55.13 40.41 55.42 38.89 55.50 38.68C55.58 38.48 55.78 37.72 55.95 37.00C56.93 32.83 58.84 28.30 61.59 23.62C62.60 21.91 62.84 21.57 63.73 20.58C64.16 20.10 64.74 19.33 65.00 18.88C65.71 17.65 66.27 17.30 66.81 17.74C67.05 17.95 68.56 20.22 69.13 21.24C69.38 21.69 69.99 22.77 70.50 23.62C73.40 28.59 73.34 28.40 72.53 29.75C71.59 31.32 70.28 33.57 70.13 33.88C69.41 35.29 68.73 35.05 67.50 32.96C66.58 31.40 65.77 31.29 65.24 32.67C65.16 32.89 64.91 33.46 64.68 33.94C63.77 35.88 63.27 37.24 63.07 38.29C62.96 38.89 62.75 39.73 62.60 40.16C62.19 41.36 62.11 46.50 62.48 47.73C62.62 48.19 62.85 49.00 63.00 49.54C64.21 54.08 67.37 57.15 70.11 56.45C73.50 55.58 76.46 51.53 79.44 43.69C80.34 41.33 80.74 41.36 82.19 43.89C82.39 44.25 82.86 45.06 83.22 45.68C84.97 48.69 85.02 48.93 84.31 50.75C84.07 51.37 83.88 51.90 83.88 51.94C83.88 52.34 81.11 57.95 79.96 59.88C76.70 65.34 73.17 69.11 70.16 70.34C68.90 70.86 65.67 71.07 64.56 70.70ZM40.22 63.93C40.76 63.55 40.35 62.63 37.88 58.62C36.65 56.63 36.78 56.68 32.96 56.51C31.40 56.44 30.06 56.35 29.99 56.31C29.92 56.27 29.67 56.30 29.43 56.38C28.68 56.63 28.72 57.17 29.60 58.47C29.87 58.87 30.37 59.69 30.71 60.31C32.72 63.92 32.46 63.74 36.00 63.94C39.72 64.15 39.91 64.15 40.22 63.93ZM20.61 46.49C12.32 46.40 12.01 46.38 11.72 45.95C11.41 45.49 11.65 45.10 15.22 40.33C17.20 37.69 19.43 34.70 20.19 33.68C20.94 32.67 22.01 31.21 22.56 30.45C23.11 29.68 23.91 28.60 24.34 28.06C24.77 27.51 26.81 24.81 28.87 22.06C33.99 15.23 34.38 14.73 34.88 14.44C35.45 14.11 63.81 14.12 64.34 14.45C64.87 14.79 64.73 15.31 63.73 16.63C60.01 21.53 59.98 21.57 59.15 21.76C58.90 21.82 54.90 21.87 50.28 21.87C43.04 21.87 41.81 21.90 41.50 22.06C41.18 22.23 40.69 22.80 39.22 24.71C38.80 25.26 38.77 25.79 39.15 26.06C39.39 26.22 40.07 26.25 43.93 26.26C51.19 26.28 53.53 26.38 53.96 26.70C54.57 27.15 54.45 27.68 53.50 28.86C53.29 29.11 52.58 30.04 51.93 30.94C50.62 32.71 49.87 33.55 49.35 33.82C49.07 33.97 47.67 34.00 40.93 34.00C31.48 34.00 32.62 33.79 30.95 35.88C29.47 37.71 29.35 37.91 29.40 38.33C29.47 38.99 29.43 38.98 38.13 39.01C46.65 39.03 46.88 39.05 47.06 39.61C47.18 39.99 46.92 40.40 44.87 43.12C42.85 45.80 42.38 46.29 41.66 46.49C41.13 46.64 33.95 46.64 20.61 46.49Z\"/><path d=\"M73.00 78.62H78.20M75.60 78.00V86.00M79.76 86.00V78.00L82.88 82.96L85.38 78.00V86.00\" fill=\"none\" stroke=\"#000\" stroke-width=\"1.25\" stroke-linejoin=\"miter\" stroke-miterlimit=\"4\"/>"}, "reg": {"vb": [3, 3, 100, 100], "inner": "<rect x=\"3\" y=\"3\" width=\"100\" height=\"100\" fill=\"#fff\"/><rect x=\"4.5\" y=\"4.5\" width=\"97\" height=\"97\" fill=\"none\" stroke=\"#000\" stroke-width=\"3\"/><path fill-rule=\"evenodd\" d=\"M33.26 87.24C32.69 86.98 32.20 86.41 31.50 85.15C31.20 84.62 30.68 83.71 30.33 83.12C29.98 82.54 29.38 81.47 28.99 80.75C26.07 75.33 25.43 74.15 24.93 73.37C24.59 72.82 23.77 71.35 22.37 68.75C21.51 67.14 20.01 64.48 19.87 64.31C19.74 64.15 18.44 61.75 17.59 60.12C17.26 59.47 16.70 58.53 16.36 58.04C14.89 55.90 14.87 54.88 16.27 54.49C17.07 54.27 34.53 54.26 37.07 54.47C47.63 55.36 54.42 59.12 57.68 65.88C60.77 72.27 55.72 76.19 44.03 76.46C41.30 76.53 40.83 76.57 40.51 76.76C39.75 77.22 39.91 78.14 41.05 79.92C41.29 80.31 41.70 81.03 41.95 81.53C42.20 82.03 42.80 83.05 43.28 83.79C44.26 85.32 44.50 85.83 44.50 86.38C44.50 86.77 44.04 87.36 43.72 87.39C41.60 87.52 33.65 87.41 33.26 87.24ZM70.89 76.49C66.30 75.88 61.62 69.33 60.39 61.79C59.56 56.69 59.91 49.04 61.19 44.71C61.35 44.15 61.71 42.93 61.99 42.00C63.10 38.23 65.26 33.50 67.56 29.75C67.92 29.17 68.37 28.41 68.57 28.06C69.29 26.78 72.21 23.00 72.96 22.39C73.46 21.98 74.04 21.88 74.50 22.13C74.75 22.26 74.82 22.38 76.00 24.50C76.36 25.15 76.96 26.19 77.32 26.81C77.68 27.43 78.14 28.31 78.35 28.77C78.55 29.22 78.94 29.93 79.21 30.33C80.36 32.05 80.36 32.74 79.18 34.52C78.79 35.09 78.25 36.01 77.97 36.55C76.78 38.83 75.64 39.16 74.80 37.46C73.71 35.29 72.64 35.19 71.62 37.15C71.33 37.72 70.95 38.41 70.78 38.67C70.10 39.75 68.79 43.45 68.45 45.20C67.26 51.47 68.40 56.95 71.55 60.07C73.44 61.96 74.80 62.44 76.71 61.89C78.54 61.37 81.74 58.30 83.32 55.56C83.51 55.22 83.84 54.69 84.04 54.39C84.64 53.51 86.35 50.08 86.63 49.20C87.38 46.87 88.69 46.87 89.76 49.20C90.02 49.76 90.43 50.52 90.66 50.89C91.79 52.65 92.00 53.43 91.69 54.64C91.50 55.41 89.80 59.04 89.16 60.04C88.99 60.31 88.62 61.00 88.34 61.55C88.07 62.11 87.61 62.93 87.32 63.38C87.04 63.82 86.64 64.47 86.44 64.81C86.25 65.15 85.74 65.90 85.33 66.49C80.23 73.67 75.31 77.08 70.89 76.49ZM44.00 69.94C44.84 69.50 44.63 68.49 43.28 66.48C42.94 65.97 42.37 64.99 42.01 64.28C40.93 62.18 40.11 61.62 38.07 61.62C37.55 61.62 36.28 61.56 35.25 61.49C33.12 61.33 32.60 61.39 32.17 61.82C31.62 62.36 31.79 63.21 32.76 64.76C33.08 65.28 33.53 66.07 33.75 66.51C35.27 69.52 35.83 69.86 39.48 70.01C40.96 70.07 42.20 70.16 42.24 70.20C42.36 70.32 43.62 70.14 44.00 69.94ZM15.22 51.26C14.10 50.92 14.47 49.74 16.32 47.75C16.87 47.16 17.79 46.07 18.38 45.32C18.96 44.57 20.03 43.25 20.75 42.38C21.48 41.52 22.26 40.56 22.50 40.25C22.74 39.94 23.58 38.90 24.38 37.94C25.17 36.98 26.18 35.74 26.61 35.19C27.04 34.64 28.43 32.92 29.69 31.38C31.86 28.71 34.24 25.77 35.75 23.88C39.43 19.28 39.92 18.77 40.96 18.41C41.34 18.27 53.83 18.21 70.34 18.25C71.74 18.25 71.50 19.65 69.77 21.52C69.24 22.09 68.51 22.94 68.15 23.40C67.25 24.54 66.33 25.34 65.74 25.50C65.41 25.59 62.30 25.63 56.50 25.62C46.10 25.60 47.11 25.43 45.30 27.51C43.83 29.20 43.73 29.38 43.77 29.96C43.86 31.02 43.60 30.98 51.91 30.92C59.78 30.85 59.69 30.85 59.92 31.52C60.15 32.17 60.11 32.23 57.75 35.01C54.79 38.50 56.15 38.14 45.89 38.17C35.80 38.19 36.96 37.97 34.96 40.23C32.99 42.45 32.74 42.91 33.12 43.62C33.39 44.13 33.78 44.15 42.47 44.11C51.38 44.08 51.29 44.07 51.45 44.69C51.58 45.21 51.42 45.52 50.44 46.69C49.91 47.31 49.04 48.35 48.50 49.02C47.55 50.18 46.90 50.79 46.26 51.12C45.97 51.28 15.70 51.41 15.22 51.26Z\"/><circle cx=\"85.50\" cy=\"87.50\" r=\"7.05\" fill=\"none\" stroke=\"#000\" stroke-width=\"0.9\"/><path d=\"M83.39 91.03V83.97H86.20a2.11 2.11 0 0 1 0 4.23H83.39M85.50 88.20L88.32 91.03\" fill=\"none\" stroke=\"#000\" stroke-width=\"0.77\"/>"}};
const SIZES=[
 {k:"L",w:1.764,h:0.718,inlay:"EOS-241-M830",epc:"tm",pos:"bottom right"},
 {k:"Y",w:1.85,h:0.91,inlay:"EOS-261-M830",epc:"tm",pos:"bottom right"},
 {k:"S",w:2.91,h:0.47,inlay:"EOS-430-M730",epc:"reg",pos:"right, centered vertically"},
 {k:"B",w:2.126,h:1.339,inlay:"EOS-300-M730",epc:"tm",pos:"bottom left"},
 {k:"W",w:3.0,h:1.0,inlay:"EOS-450-M730",epc:"tm",pos:"top right"},
 {k:"C",w:2,h:1,inlay:"Custom",epc:"tm",pos:"bottom right",custom:true}
];
const INLAYS=["EOS-241-M830","EOS-261-M830","EOS-261-M730","EOS-430","EOS-430-M730","EOS-300-M730","EOS-450-M730","Custom"];
const INLAY_SIZE={"EOS-241-M830":"L","EOS-261-M830":"Y","EOS-261-M730":"Y","EOS-430":"S","EOS-430-M730":"S","EOS-300-M730":"B","EOS-450-M730":"W"};
const VARS={1:["Text only","Description, item no., UPC"],2:["Barcode","Description, barcode"],3:["Barcode + item no.","Description, item no., barcode"]};
const layoutName=(L,v,sh)=>v?((L==="S"&&v===1)?"Description, UPC":VARS[v][1]):["Description",sh.n&&"item no.",sh.u&&"UPC number",sh.b&&"barcode"].filter((x,i)=>i===0?sh.d:x).filter(Boolean).join(", ")||"Nothing printed";
const FONT="Helvetica, Arial, sans-serif",BLACK="#1a1a1a";
/* The whole label prints with one ribbon, so its text, barcodes and EPC mark take the print color. White print is drawn on
   a gray label, or nothing would show. A color with no entry here is drawn black. */
const PRINT_COLORS={Blue:"#1f4fa3",Silver:"#8b9096",Gold:"#a98528",Red:"#c1272d",White:"#ffffff"};
let INK=BLACK,_ground="#fff";
/* A Pantone color brings its own screen color: {ink, light: too pale to show on white, reads: dark to a scanner's red light} */
const isPantone=name=>/^PANTONE /.test(name);
function printOf(f){
  const name=f.printcolor.trim(),hex=isPantone(name)&&/^#[0-9a-f]{6}$/i.test(f.printhex)?f.printhex:"",own=Object.hasOwn(PRINT_COLORS,name),ink=hex||(own?PRINT_COLORS[name]:BLACK);
  const [r,g,b]=[1,3,5].map(i=>parseInt(ink.slice(i,i+2),16));
  return{ink,listed:!!hex||name===""||name==="Black"||own,light:0.299*r+0.587*g+0.114*b>200,reads:r<0x60}}
const setPrint=p=>{INK=p?p.ink:BLACK;_ground=p&&p.light?"#4b5563":"#fff"};
const epcMark=k=>{const t=EPC_VEC[k].inner;return INK===BLACK?t:t.replace(/#fff/g,_ground).replace(/#000/g,INK).replace('<path fill-rule="evenodd"',`<path fill="${INK}" fill-rule="evenodd"`)};
const MOD=1.1;

/* ---------- UPC-A ---------- */
const LC=["0001101","0011001","0010011","0111101","0100011","0110001","0101111","0111011","0110111","0001011"];
const RC=LC.map(s=>s.replace(/[01]/g,c=>c==="0"?"1":"0"));
function upcModules(u){let b="101";for(let i=0;i<6;i++)b+=LC[+u[i]];b+="01010";for(let i=6;i<12;i++)b+=RC[+u[i]];return b+"101"}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function barcode(cx,y,h,upc,ds,m=MOD,gp,even){
  /* printed UPC-A look: normal bars stop above the digits, the three guard bars run down to the digit baseline,
     big digits sit between the guards, outer digits sit outside the bars (proportions measured from an approved proof) */
  const x=cx-95*m/2,bits=upcModules(upc),cap=0.72*ds,gap=gp??3.4*m;let o="",i=0;
  const ext=gap+0.5*cap,isG=k=>k<10||(k>=45&&k<50)||k>=85; /* guards + the outer digits' own bars run down to mid-digit, like a printed UPC-A */
  while(i<bits.length){
    if(bits[i]==="1"){let j=i;while(j<bits.length&&bits[j]==="1"&&isG(j)===isG(i))j++;
      o+=`<rect x="${(x+i*m).toFixed(3)}" y="${y}" width="${((j-i)*m).toFixed(3)}" height="${(h+(isG(i)?ext:0)).toFixed(2)}" fill="${INK}"/>`;i=j}else i++}
  const by=(y+h+gap+cap).toFixed(2);
  const t=(px,s)=>`<text x="${px.toFixed(2)}" y="${by}" font-size="${ds}" text-anchor="middle" fill="${INK}">${s}</text>`;
  let d=t(x-6.9*m,upc[0])+t(x+101.3*m,upc[11]);
  /* even: a picked size can be bigger, so each digit gets an equal seventh of a symbol and stays clear of the guard bars */
  const [a,b,p,q]=even?[13.5,53.5,7,7]:[13.4,52.8,7.2,7.3];
  for(let k=0;k<5;k++){d+=t(x+(a+p*k)*m,upc[1+k])+t(x+(b+q*k)*m,upc[6+k])}
  return o+d;
}

/* ---------- SGTIN-96 ---------- */
/* company prefix check. Returns the prefix length to use, or why there isn't one. */
function prefixCheck(raw,upc,chosen,waiting,chosenOk=true){
  const r={ok:false,plen:0,prefix:"",fromPrefix:false,hint:"",hintClass:"",issues:[]};
  if(waiting){r.hint="Waiting on the customer.";return r}
  const d=String(raw||"").replace(/\D/g,""),body=upc?upc.slice(1,13):"";
  if(d){
    if(d.length<6||d.length>12){r.hint=`A GS1 company prefix is 6 to 12 digits (${d.length} entered).`;r.hintClass="bad";r.issues.push(["bad","GS1 company prefix must be 6 to 12 digits"]);return r}
    let p=d;
    /* a U.P.C. company prefix (no leading 0) becomes a GS1 prefix by adding a 0 in front */
    if(body&&!body.startsWith(p)&&p.length<12&&body.startsWith("0"+p)){p="0"+p;r.hint=`Entered as a U.P.C. company prefix. In the EPC it is ${p} (${p.length} digits).`;r.hintClass="okc"}
    r.prefix=p;r.plen=p.length;r.fromPrefix=true;
    if(body&&!body.startsWith(p)){r.plen=0;r.hint=`This UPC does not start with ${p}. Check the prefix and the UPC.`;r.hintClass="bad";r.issues.push(["bad","GS1 company prefix does not match the first digits of the UPC"]);return r}
    if(!r.hint){r.hint=body?`Matches the UPC. Prefix length set to ${p.length} digits.`:`${p.length}-digit prefix.`;r.hintClass=body?"okc":""}
    r.ok=true;return r}
  r.hint=chosenOk?"Best option: enter it and the length is set for you.":"From the customer's GS1 registration.";
  if(!chosen||!chosenOk){r.issues.push(["bad","Company prefix is needed. Ask the customer for their GS1 company prefix."]);return r}
  r.plen=chosen;r.prefix=body?body.slice(0,chosen):"";r.ok=true;
  r.issues.push(["warn",`Prefix length ${chosen} was chosen by hand. Confirm it against the customer's GS1 company prefix.`]);
  return r;
}

/* ---------- EPC schemes: SGTIN-96, SGTIN-198, SSCC-96, GRAI-96, GIAI-96, customer prefix + serial ---------- */
/* partition tables (GS1 EPC Tag Data Standard). Index = partition value; company prefix of 12..6 digits */
const CPB=[40,37,34,30,27,24,20];                 /* company prefix bits */
const P2B={sgtin:[4,7,10,14,17,20,24],grai:[4,7,10,14,17,20,24],sscc:[18,21,24,28,31,34,38],giai:[42,45,48,52,55,58,62]};
const partOf=plen=>12-plen;
const SCHEMES={
  "SGTIN-96":{fam:"sgtin",bits:96,label:"SGTIN-96 (item, numeric serial)"},
  "SGTIN-198":{fam:"sgtin",bits:198,label:"SGTIN-198 (item, letters allowed in serial)"},
  "SSCC-96":{fam:"sscc",bits:96,label:"SSCC-96 (case or pallet)"},
  "GRAI-96":{fam:"grai",bits:96,label:"GRAI-96 (returnable asset)"},
  "GIAI-96":{fam:"giai",bits:96,label:"GIAI-96 (fixed asset)"},
  "PFX":{fam:"pfx",bits:96,label:"Customer prefix + serial"}
};
const FILTERS={
  sgtin:[[1,"1 - item sold at checkout"],[0,"0 - all others"],[2,"2 - full case"],[3,"3 - reserved by GS1"],
    [4,"4 - inner pack"],[5,"5 - reserved by GS1"],[6,"6 - unit load (pallet)"],[7,"7 - part inside an item"]],
  sscc:[[0,"0 - all others"],[2,"2 - full case for transport"],[6,"6 - unit load (pallet)"]],
  grai:[[0,"0 - all others"]],
  giai:[[0,"0 - all others"],[1,"1 - rail vehicle"]]
};
const MAX38=(1n<<38n)-1n;
/* characters SGTIN-198 may hold in its serial (GS1 AI encodable set 82), and the ones a URI must escape */
const CS82=/^[!"%&'()*+,\-./0-9:;<=>?A-Z_a-z]*$/;
const uriEsc=s=>s.replace(/["%&/<>?]/g,c=>"%"+c.charCodeAt(0).toString(16).toUpperCase());
const pow10=n=>10n**BigInt(n);
const acc=(a,v,n)=>(a<<BigInt(n))|BigInt(v);
const hexOf=(a,bits)=>{const pad=(16-bits%16)%16;return(a<<BigInt(pad)).toString(16).toUpperCase().padStart((bits+pad)/4,"0")};

/* Everything about a scheme except the per-label serial. Returns {ok,err,make(serial)->{hex,id,tag,human},key,max,...} */
function epcPlan(sch,o){
  const S=SCHEMES[sch];if(!S)return{err:"Unknown scheme"};
  if(S.fam==="pfx"){
    const hp=(o.hexPrefix||"").toUpperCase(),tot=o.bits/4;
    if(!/^[0-9A-F]+$/.test(hp))return{err:"Customer prefix must be hex digits (0-9, A-F)",field:"hexprefix"};
    if(hp.length>=tot)return{err:`Customer prefix must be shorter than ${tot} hex digits`,field:"hexprefix"};
    const room=tot-hp.length,dec=o.fmt==="dec",max=dec?pow10(room)-1n:(1n<<BigInt(room*4))-1n;
    return{ok:true,key:`pfx:${o.bits}:${o.fmt}:${hp}`,max,room,
      make:s=>{const tail=dec?s.toString().padStart(room,"0"):s.toString(16).toUpperCase().padStart(room,"0");return{hex:hp+tail,id:"",tag:"",human:hp+tail}}}
  }
  const plen=o.plen,p=partOf(plen),pre=o.prefix,f=BigInt(o.filter);
  if(!(plen>=6&&plen<=12)||pre.length!==plen)return{err:"Company prefix is needed",field:"gcp"};
  if(S.fam==="sgtin"){
    const g=o.gtin14;if(!/^\d{14}$/.test(g))return{err:"A valid UPC, EAN or GTIN is needed",field:"upc"};
    if(g.slice(1,1+plen)!==pre)return{err:"GS1 company prefix does not match the GTIN",field:"gcp"};
    const ir=g[0]+g.slice(1+plen,13);
    let head=acc(acc(acc(S.bits===96?0x30n:0x36n,f,3),p,3),BigInt(pre),CPB[p]);head=acc(head,BigInt(ir),P2B.sgtin[p]);
    if(S.bits===96)return{ok:true,key:"sgtin:"+g,max:MAX38,pre,ir,
      make:s=>({hex:hexOf(acc(head,s,38),96),id:`urn:epc:id:sgtin:${pre}.${ir}.${s}`,tag:`urn:epc:tag:sgtin-96:${o.filter}.${pre}.${ir}.${s}`,human:`(01)${g}(21)${s}`})};
    const tx=o.serText||"";if(!CS82.test(tx))return{err:"Serial text has a character SGTIN-198 cannot hold",field:"sertext"};
    return{ok:true,key:"sgtin:"+g,pre,ir,max:pow10(20-tx.length)-1n,
      make:s=>{const ser=tx+s.toString();let a=head;for(let i=0;i<20;i++)a=acc(a,i<ser.length?ser.charCodeAt(i):0,7);
        return{hex:hexOf(a,198),id:`urn:epc:id:sgtin:${pre}.${ir}.${uriEsc(ser)}`,tag:`urn:epc:tag:sgtin-198:${o.filter}.${pre}.${ir}.${uriEsc(ser)}`,human:`(01)${g}(21)${ser}`,ser}}};
  }
  const head=acc(acc(acc({sscc:0x31n,grai:0x33n,giai:0x34n}[S.fam],f,3),p,3),BigInt(pre),CPB[p]);
  if(S.fam==="sscc"){
    const ext=String(o.ext??"0");if(!/^\d$/.test(ext))return{err:"Extension digit must be 0-9",field:"ssccext"};
    const w=16-plen;
    return{ok:true,key:`sscc:${pre}:${ext}`,max:pow10(w)-1n,pre,
      make:s=>{const sr=ext+s.toString().padStart(w,"0"),d17=ext+pre+s.toString().padStart(w,"0"),sscc=d17+gtinCheck(d17);
        return{hex:hexOf(acc(acc(head,BigInt(sr),P2B.sscc[p]),0,24),96),id:`urn:epc:id:sscc:${pre}.${sr}`,tag:`urn:epc:tag:sscc-96:${o.filter}.${pre}.${sr}`,human:`(00)${sscc}`}}};
  }
  if(S.fam==="grai"){
    const at=o.assetType??"",n=12-plen;
    if(!new RegExp(`^\\d{${n}}$`).test(at))return{err:n?`Asset type must be exactly ${n} digits with a ${plen}-digit prefix`:"Asset type must be empty with a 12-digit prefix",field:"assettype"};
    const h2=acc(head,BigInt(at||"0"),P2B.grai[p]),g13=pre+at+gtinCheck("0"+pre+at).slice(-1);
    return{ok:true,key:`grai:${pre}:${at}`,max:MAX38,pre,
      make:s=>({hex:hexOf(acc(h2,s,38),96),id:`urn:epc:id:grai:${pre}.${at}.${s}`,tag:`urn:epc:tag:grai-96:${o.filter}.${pre}.${at}.${s}`,human:`(8003)0${g13}${s}`})};
  }
  /* giai: the asset reference itself counts up, one per label */
  const ab=P2B.giai[p];
  return{ok:true,key:`giai:${pre}`,max:(1n<<BigInt(ab))-1n,pre,
    make:s=>({hex:hexOf(acc(head,s,ab),96),id:`urn:epc:id:giai:${pre}.${s}`,tag:`urn:epc:tag:giai-96:${o.filter}.${pre}.${s}`,human:`(8004)${pre}${s}`})};
}
function gtinCheck(d){let s=0;const n=d.length;for(let i=0;i<n;i++)s+=(+d[n-1-i])*(i%2===0?3:1);return String((10-s%10)%10)}

/* ---------- barcodes ---------- */
/* EAN-13: first digit sets the left-half parity; the bars otherwise match UPC-A (a UPC-A is an EAN-13 starting with 0) */
const EAN_PAR=["LLLLLL","LLGLGG","LLGGLG","LLGGGL","LGLLGG","LGGLLG","LGGGLL","LGLGLG","LGLGGL","LGGLGL"];
const GC=RC.map(s=>s.split("").reverse().join(""));
function eanModules(e){let b="101";const par=EAN_PAR[+e[0]];for(let i=1;i<7;i++)b+=(par[i-1]==="L"?LC:GC)[+e[i]];b+="01010";for(let i=7;i<13;i++)b+=RC[+e[i]];return b+"101"}
function barcodeEAN(cx,y,h,ean,ds,m=MOD,gp){
  const x=cx-95*m/2,bits=eanModules(ean),cap=0.72*ds,gap=gp??3.4*m;let o="",i=0;
  const ext=gap+0.5*cap,isG=k=>k<3||(k>=45&&k<50)||k>=92;
  while(i<bits.length){if(bits[i]==="1"){let j=i;while(j<bits.length&&bits[j]==="1"&&isG(j)===isG(i))j++;
      o+=`<rect x="${(x+i*m).toFixed(3)}" y="${y}" width="${((j-i)*m).toFixed(3)}" height="${(h+(isG(i)?ext:0)).toFixed(2)}" fill="${INK}"/>`;i=j}else i++}
  const by=(y+h+gap+cap).toFixed(2),t=(px,s)=>`<text x="${px.toFixed(2)}" y="${by}" font-size="${ds}" text-anchor="middle" fill="${INK}">${s}</text>`;
  let d=t(x-6.9*m,ean[0]);for(let k=0;k<6;k++)d+=t(x+(6.5+7*k)*m,ean[1+k])+t(x+(53.5+7*k)*m,ean[7+k]);
  return o+d}
/* Code 128: set B for text, set C for runs of digits (two digits per symbol) */
const C128="212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232".split(" ");
function code128Values(t){
  if(!t.length||!/^[\x20-\x7E]+$/.test(t))return null;
  const c=[];let set="",i=0;const dig=k=>{let j=k;while(j<t.length&&t[j]>="0"&&t[j]<="9")j++;return j-k};
  while(i<t.length){const r=dig(i),edge=i===0||i+r===t.length;
    if(set==="C"?r>=2:r>=(edge?4:6)){const n=r-(r%2);if(set!=="C"){c.push(set?99:105);set="C"}for(let k=0;k<n;k+=2)c.push(+t.substr(i+k,2));i+=n;continue}
    if(set!=="B"){c.push(set?100:104);set="B"}c.push(t.charCodeAt(i)-32);i++}
  let s=c[0];for(let k=1;k<c.length;k++)s+=c[k]*k;c.push(s%103);return c}
function code128Modules(t){const v=code128Values(t);if(!v)return null;let b="";
  for(const x of [...v.map(k=>C128[k]),"2331112"])for(let k=0;k<x.length;k++)b+=(k%2?"0":"1").repeat(+x[k]);return b}
function barsSvg(x,y,bits,m,h){let o="",i=0;while(i<bits.length){if(bits[i]==="1"){let j=i;while(bits[j]==="1")j++;o+=`<rect x="${(x+i*m).toFixed(3)}" y="${y.toFixed(2)}" width="${((j-i)*m).toFixed(3)}" height="${h.toFixed(2)}" fill="${INK}"/>`;i=j}else i++}return o}
/* Data Matrix ECC 200, square sizes 10x10 to 48x48 */
const DM_SIZES=[[10,3,5],[12,5,7],[14,8,10],[16,12,12],[18,18,14],[20,22,18],[22,30,20],[24,36,24],[26,44,28],[32,62,36],[36,86,42],[40,114,48],[44,144,56],[48,174,68]];
const GF_EXP=new Array(512),GF_LOG=new Array(256);
(()=>{let x=1;for(let i=0;i<255;i++){GF_EXP[i]=x;GF_LOG[x]=i;x<<=1;if(x&256)x^=0x12D}for(let i=255;i<512;i++)GF_EXP[i]=GF_EXP[i-255]})();
const gmul=(a,b)=>a&&b?GF_EXP[GF_LOG[a]+GF_LOG[b]]:0;
function rsEcc(data,n){let g=[1];for(let i=1;i<=n;i++){const ng=new Array(g.length+1).fill(0);for(let j=0;j<g.length;j++){ng[j]^=g[j];ng[j+1]^=gmul(g[j],GF_EXP[i])}g=ng}
  const e=new Array(n).fill(0);for(const d of data){const f=d^e[0];e.shift();e.push(0);for(let j=0;j<n;j++)e[j]^=gmul(g[j+1],f)}return e}
function dmPlace(nr,nc,cw){
  const M=new Array(nr*nc).fill(-1);
  const mod=(r,c,ch,bit)=>{if(r<0){r+=nr;c+=4-((nr+4)%8)}if(c<0){c+=nc;r+=4-((nc+4)%8)}M[r*nc+c]=(cw[ch-1]>>(8-bit))&1};
  const utah=(r,c,ch)=>{mod(r-2,c-2,ch,1);mod(r-2,c-1,ch,2);mod(r-1,c-2,ch,3);mod(r-1,c-1,ch,4);mod(r-1,c,ch,5);mod(r,c-2,ch,6);mod(r,c-1,ch,7);mod(r,c,ch,8)};
  const corner=(ch,pts)=>pts.forEach(([r,c],k)=>mod(r,c,ch,k+1));
  let ch=1,r=4,c=0;
  do{
    if(r===nr&&c===0)corner(ch++,[[nr-1,0],[nr-1,1],[nr-1,2],[0,nc-2],[0,nc-1],[1,nc-1],[2,nc-1],[3,nc-1]]);
    if(r===nr-2&&c===0&&nc%4)corner(ch++,[[nr-3,0],[nr-2,0],[nr-1,0],[0,nc-4],[0,nc-3],[0,nc-2],[0,nc-1],[1,nc-1]]);
    if(r===nr-2&&c===0&&nc%8===4)corner(ch++,[[nr-3,0],[nr-2,0],[nr-1,0],[0,nc-2],[0,nc-1],[1,nc-1],[2,nc-1],[3,nc-1]]);
    if(r===nr+4&&c===2&&!(nc%8))corner(ch++,[[nr-1,0],[nr-1,nc-1],[0,nc-3],[0,nc-2],[0,nc-1],[1,nc-3],[1,nc-2],[1,nc-1]]);
    do{if(r<nr&&c>=0&&M[r*nc+c]===-1)utah(r,c,ch++);r-=2;c+=2}while(r>=0&&c<nc);
    r+=1;c+=3;
    do{if(r>=0&&c<nc&&M[r*nc+c]===-1)utah(r,c,ch++);r+=2;c-=2}while(r<nr&&c>=0);
    r+=3;c+=1;
  }while(r<nr||c<nc);
  if(M[nr*nc-1]===-1){M[nr*nc-1]=M[nr*nc-nc-2]=1;M[nr*nc-2]=M[nr*nc-nc-1]=0}
  return M}
/* returns a square matrix of 0/1 (no quiet zone), or null if too long. gs1=true starts with FNC1 for GS1 element strings */
function dataMatrix(text,gs1){
  const b=[...new TextEncoder().encode(text)],c=gs1?[232]:[];
  for(let i=0;i<b.length;i++){const x=b[i];
    if(x>=48&&x<=57&&i+1<b.length&&b[i+1]>=48&&b[i+1]<=57){c.push(130+(x-48)*10+(b[i+1]-48));i++}
    else if(x<128)c.push(x+1);else c.push(235,x-127)}
  const sz=DM_SIZES.find(s=>s[1]>=c.length);if(!sz)return null;
  const [S,cap,nE]=sz;
  if(c.length<cap)c.push(129);
  while(c.length<cap){const pos=c.length+1;let v=129+((149*pos)%253)+1;if(v>254)v-=254;c.push(v)}
  const all=c.concat(rsEcc(c,nE)),R=S>26?2:1,D=S/R-2,map=dmPlace(R*D,R*D,all);
  const G=[...Array(S)].map(()=>new Array(S).fill(0));
  for(let rr=0;rr<R;rr++)for(let rc=0;rc<R;rc++){const y0=rr*(D+2),x0=rc*(D+2);
    for(let k=0;k<D+2;k++){G[y0+k][x0]=1;G[y0+D+1][x0+k]=1;if(k%2===0)G[y0][x0+k]=1;if(k%2===1)G[y0+k][x0+D+1]=1}
    for(let i=0;i<D;i++)for(let j=0;j<D;j++)G[y0+1+i][x0+1+j]=map[(rr*D+i)*(R*D)+rc*D+j]}
  return G}
function qrMatrix(text){try{const q=qrLib()(0,"M");q.addData(text);q.make();const n=q.getModuleCount();return[...Array(n)].map((_,r)=>[...Array(n)].map((_,c)=>q.isDark(r,c)?1:0))}catch(e){return null}}
function matrixSvg(G,x,y,side,quiet){const n=G.length,u=side/(n+2*quiet);let o="";
  for(let r=0;r<n;r++){let c=0;while(c<n){if(G[r][c]){let j=c;while(j<n&&G[r][j])j++;o+=`<rect x="${(x+(quiet+c)*u).toFixed(3)}" y="${(y+(quiet+r)*u).toFixed(3)}" width="${((j-c)*u+0.02).toFixed(3)}" height="${(u+0.02).toFixed(3)}" fill="${INK}"/>`;c=j}else c++}}
  return o}

/* product number: 11 (UPC, check digit added), 12 UPC-A, 13 EAN-13, 14 GTIN-14 */
function parseCode(raw){const d=String(raw||"").replace(/\D/g,"");
  if(!d)return{ok:false,d,msg:"",empty:true};
  if(d.length===11){const u=d+gtinCheck(d);return{ok:true,d,kind:"UPC-A",shown:u,g14:"00"+u,upc:u,ean:"0"+u,msg:`Check digit added: ${u}`}}
  if(d.length>=12&&d.length<=14){const good=gtinCheck(d.slice(0,-1));
    if(good!==d.slice(-1))return{ok:false,d,msg:`Check digit should be ${good}.`,bad:`UPC/EAN check digit should be ${good}`};
    const g14=d.padStart(14,"0"),kind=["UPC-A","EAN-13","GTIN-14"][d.length-12];
    return{ok:true,d,kind,shown:d,g14,upc:g14.startsWith("00")?g14.slice(2):null,ean:g14[0]==="0"?g14.slice(1):null,msg:`${kind}, check digit is valid.`}}
  return{ok:false,d,msg:`${d.length} digits entered.`,bad:"UPC must be 11 or 12 digits (13 for EAN-13, 14 for GTIN-14)"}}

/* ---------- text fitting (wrap first, then shrink) ---------- */
/* text widths come from the browser's canvas; tests give their own measurer */
let _cx=null,_measure=(t,fs,face,look="")=>{_cx=_cx||document.createElement("canvas").getContext("2d");_cx.font=look+fs+"px "+face;return _cx.measureText(t).width};
/* licensed fonts a label can use; the files are on the host PC (label-fonts.js). _face is the font of the label being drawn. */
const LABEL_FONTS=["Bogle","Bogle Bold","Bogle Black"],faceOf=name=>LABEL_FONTS.includes(name)?`'${name}', ${FONT}`:FONT;
let _face=FONT;
/* an item's own style, over the label font: {b: bold, i: italic, u: underline, f: font}. _style is the item's being drawn. */
const TEXT_FONTS=["Arial","Arial Narrow","Arial Black","Verdana","Tahoma","Times New Roman","Georgia","Courier New"];
let _styles={},_style=null;
const styled=(key,fn)=>{const face=_face,was=_style;_style=_styles[key]||null;
  if(_style&&_style.f)_face=LABEL_FONTS.includes(_style.f)?faceOf(_style.f):`'${_style.f}', ${FONT}`;
  try{return fn()}finally{_face=face;_style=was}};
const look=()=>_style?(_style.i?"italic ":"")+(_style.b?"bold ":""):"";
const faceAttr=()=>(_face===FONT?"":` font-family="${_face}"`)+(_style?(_style.b?' font-weight="700"':"")+(_style.i?' font-style="italic"':"")+(_style.u?' text-decoration="underline"':""):"");
const setMeasurer=fn=>{_measure=fn},meas=(t,fs,face)=>face?_measure(t,fs,face):_measure(t,fs,_face,look());
const PT=100/72;
function wrapText(t,fs,maxW,maxLines){
  const words=t.split(/\s+/).filter(Boolean);let lines=[];let cur="";
  for(const w of words){
    if(meas(w,fs)>maxW)return null;
    const tr=cur?cur+" "+w:w;
    if(meas(tr,fs)<=maxW)cur=tr;else{lines.push(cur);cur=w}
  }
  if(cur)lines.push(cur);
  if(lines.length===2){let best=lines,bw=Math.max(meas(lines[0],fs),meas(lines[1],fs));
    for(let i=1;i<words.length;i++){const l1=words.slice(0,i).join(" "),l2=words.slice(i).join(" "),m=Math.max(meas(l1,fs),meas(l2,fs));
      if(m<bw-0.01&&m<=maxW){bw=m;best=[l1,l2]}}
    lines=best}
  return lines.length<=maxLines?lines:null;
}
function fitBlock(t,fs0,minFs,maxW,maxLines){
  if(!t)return{lines:[],fs:fs0};
  for(let fs=fs0;fs>=minFs-0.001;fs-=0.2){const r=wrapText(t,fs,maxW,maxLines);if(r)return{lines:r,fs}}
  const fs=Math.max(4,Math.min(minFs,maxW/meas(t,minFs)*minFs));
  return{lines:[t],fs,over:true};
}

/* ---------- label art ---------- */
const PRESETS=(L,v)=>v===1?(L==="S"?{d:1,n:0,u:1,b:0}:{d:1,n:1,u:1,b:0}):v===2?{d:1,n:0,u:0,b:1}:{d:1,n:1,u:0,b:1};
const matchV=(L,sh)=>{for(const v of [1,2,3]){const p=PRESETS(L,v);if(!!sh.d===!!p.d&&!!sh.n===!!p.n&&!!sh.u===!!p.u&&!!sh.b===!!p.b)return v}return 0};
function makeArt(L,show,W,H,f,notes){
  let minRatio=1;const o=[];const off=f.off||{};
  const G=(k,s)=>s?`<g data-obj="${k}"${off[k]?` transform="${offTf(off[k])}"`:""}>${s}</g>`:"";
  const digits=(ds,m)=>f.code?f.code.size(ds,m,H):ds;
  const bc=(cx,y,h,ds,m,gp)=>f.code?f.code(cx,y,h,ds,m,gp):barcode(cx,y,h,f.upc,ds,m,gp);
  const EPC=(x,y,sz0)=>{const sz=sz0-PT,d=PT/2;x+=d;y+=d;return f.epc==="none"?"":`<svg x="${x}" y="${y}" width="${sz}" height="${sz}" viewBox="${EPC_VEC[f.epc].vb.join(" ")}">${epcMark(f.epc)}</svg>`};
  const D=show.d?f.desc:"",N=show.n?f.item:"",U=show.u?f.upc:"",hasBC=!!show.b;
  const items=[D&&[D,2,"desc"],N&&[N,1,"item"],U&&[U,1,"upc"]].filter(Boolean);
  const LH=1.2,GAP=3;
  const stackH=bl=>bl.reduce((a,x)=>a+x.lines.length*(x.fs*LH+GAP),0)-(bl.length?GAP:0);
  const fit=(FS,MIN,mw,maxH,extra)=>{
    for(let fs=FS;fs>=MIN-0.001;fs-=0.2){
      const bl=items.map(([t,ml,k])=>styled(k,()=>fitBlock(t,fs,fs,mw,ml)));
      if(bl.some(b=>b.over))continue;
      if(stackH(bl)+extra(bl)<=maxH)return bl}
    const bl=items.map(([t,ml,k])=>styled(k,()=>fitBlock(t,MIN,MIN,mw,ml)));bl.forEach(b=>b.over=true);return bl};
  const text=(cx,y,bl)=>{bl.forEach((b,i)=>styled(items[i][2],()=>{let s="";for(const ln of b.lines){s+=`<text x="${cx.toFixed(1)}" y="${(y+b.fs*0.9).toFixed(2)}" font-size="${b.fs.toFixed(2)}" text-anchor="middle" fill="${INK}"${faceAttr()}>${esc(ln)}</text>`;y+=b.fs*LH+GAP}o.push(G(items[i][2],s))}));return y};
  const note=(bl,FS)=>{if(!bl.length)return;const minFs=Math.min(...bl.map(b=>b.fs));
    if(L==="L")notes.L={descPt:(bl[0].fs)/PT,descLines:D?bl[0].lines.length:0,over:bl.some(b=>b.over),minPt:minFs/PT};
    else minRatio=Math.min(minRatio,minFs/FS)};
  const C={
    L:{cx:W/2,mw:W-72,fs:6,mn:4,ds:8.2,bcs:[30,26],bdx:-17,epc:EPC(W-36,H-36,26)},
    Y:{cx:W/2,mw:W-72,fs:9,mn:6,ds:9,bcs:[36,30],bdx:-17,epc:EPC(W-36,H-36,26)},
    S:{cx:W/2,mw:210,mod:1.58,fs:7.2,mn:5,ds:8.5,bcs:[31.5,31.5],bdx:0,epc:EPC(W-36,(H-26)/2,26)},
    B:{cx:W/2,mw:W-100,fs:9.2,mn:6,ds:9,bcs:[51,45],bdx:17,epc:EPC(10,H-36,26)},
    W:{cx:W/2,mw:W-88,mod:1.58,fs:7.5,mn:5,ds:9,bcs:[49,39],bdx:0,epc:EPC(W-36,10,26)},
    C:{cx:W/2,mw:W-72,fs:Math.max(5,Math.min(9,H/9)),mn:4,ds:8.2,bcs:[30,26],bdx:-17,epc:EPC(W-36,H-36,26)}}[L];
  if(L==="S"&&hasBC&&items.length){
    /* barcode left, text block right, both centered top to bottom */
    const mS=W*0.40/95,h0S=21,dsS=digits(Math.max(Math.min(0.25*h0S/0.72,9.4*mS),7),mS),gpS=0.125*h0S,FSs=8+PT*0.5,MINs=5*PT,ds=dsS,h=Math.min(h0S,H-12-gpS-0.72*dsS),bcT=h+gpS+0.72*ds;
    const bwS=2*((47.5+7.2)*mS+4),bl=fit(FSs,MINs,(W-46)-bwS-12,H-10,()=>0);
    const tw=Math.max(...bl.flatMap((b,i)=>styled(items[i][2],()=>b.lines.map(ln=>meas(ln,b.fs))))),bw=bwS,gap=12,gw=bw+gap+tw,x0=6+((W-46)-gw)/2;
    o.push(G("bc",bc(x0+bw/2,(H-bcT)/2,h,ds,mS,gpS)));
    text(x0+bw+gap+tw/2,(H-stackH(bl))/2,bl);note(bl,FSs);o.push(G("epc",C.epc))
  }else{
    const mB=W*0.40/95,h0=21,ds=digits(Math.max(Math.min(0.25*h0/0.72,9.4*mB),7),mB),gp=0.125*h0,FS=(C.fs-1)*PT,MIN=(C.mn-1)*PT;
    /* with a barcode, text and barcode share one center line: the middle of the space the EPC box leaves free */
    const FREE={L:[8,W-40],Y:[8,W-40],C:[8,W-40]}[L];
    const cx=(hasBC&&FREE)?(FREE[0]+FREE[1])/2:C.cx,mw=(hasBC&&FREE)?FREE[1]-FREE[0]:C.mw;
    /* bars keep the proportions of a printed UPC: height about 30% of the bar width, shortened only if the text needs the room */
    let bcH=0,bl;
    if(hasBC){for(let k=1;k>=0.25;k-=0.05){bcH=h0*k+gp+0.72*ds;
        bl=fit(FS,MIN,mw,H-12,b=>(b.length?GAP:0)+bcH);
        if(!bl.some(b=>b.over)&&stackH(bl)+(bl.length?GAP:0)+bcH<=H-12)break}}
    else bl=fit(FS,MIN,mw,H-6,()=>0);
    const total=stackH(bl)+(bcH?(bl.length?GAP:0)+bcH:0);
    let y=(H-total)/2;
    y=text(cx,y,bl);
    if(bcH)o.push(G("bc",bc(cx,y,bcH-gp-0.72*ds,ds,mB,gp)));
    note(bl,FS);o.push(G("epc",C.epc))}
  notes.shrink=minRatio;
  const rx=Math.min(10,H*0.2);
  return`<rect x="0.5" y="0.5" width="${(W-1).toFixed(1)}" height="${(H-1).toFixed(1)}" rx="${rx.toFixed(1)}" fill="${_ground}" stroke="#333" stroke-width="1"/>`+o.join("");
}

function offTf(o){return o.length>2?`translate(${o[0]} ${o[1]}) translate(${o[3]} ${o[4]}) scale(${o[2]}) translate(${-o[3]} ${-o[4]})`:`translate(${o[0]} ${o[1]})`}
const BC_NAMES={upca:"UPC-A",ean13:"EAN-13",c128:"Code 128",qr:"QR code",dm:"Data Matrix"};
const BC_SRC={
  c128:[["item","Item number"],["code","UPC / EAN number"],["serial","Serial (changes per label)"],["epc","EPC hex (changes per label)"],["text","Custom text"]],
  qr:[["link","GS1 Digital Link: GTIN + serial (changes per label)"],["epc","EPC hex (changes per label)"],["item","Item number"],["text","Custom text or web address"]],
  dm:[["gs1","GS1: GTIN + serial (changes per label)"],["epc","EPC hex (changes per label)"],["item","Item number"],["text","Custom text"]]};
/* extra items: more text, barcodes, pictures and EPC marks added to the label by the toolbar */
function extraArt(list,off,W,H,c){
  return list.map(x=>{
    const tf=off[x.id]?` transform="${offTf(off[x.id])}"`:"";let body="";
    if(x.k==="bc"){
      const ty=x.ty||"c128",spec=barcodeSpec(ty,"text",{...c,text:x.t||""});
      const n={},draw=codeDrawer(spec,n,x.id),m=W*0.3/95,h0=18,ds=draw.size(Math.max(Math.min(0.25*h0/0.72,9.4*m),7),m,H),gp=0.125*h0,tot=h0+gp+0.72*ds;
      if(n.digits)c.digits[x.id]=n.digits;
      body=draw(W/2,(H-tot)/2,h0,ds,m,gp)}
    else if(x.k==="img"){const ar=x.ar>0?x.ar:1;let ih=H*0.7,iw=ih*ar;if(iw>W*0.6){iw=W*0.6;ih=iw/ar}
      body=`<image href="${esc(x.src||"")}" x="${(W/2-iw/2).toFixed(2)}" y="${(H/2-ih/2).toFixed(2)}" width="${iw.toFixed(2)}" height="${ih.toFixed(2)}" preserveAspectRatio="xMidYMid meet"/>`}
    else if(x.k==="epc"){const mk=c.epcmark==="none"?"tm":c.epcmark,sz=26-PT;
      body=`<svg x="${(W/2-sz/2).toFixed(1)}" y="${(H/2-sz/2).toFixed(1)}" width="${sz}" height="${sz}" viewBox="${EPC_VEC[mk].vb.join(" ")}">${epcMark(mk)}</svg>`}
    else{const fs=Math.min(7.2,H*0.22);body=`<text x="${(W/2).toFixed(1)}" y="${(H/2+fs*0.35).toFixed(2)}" font-size="${fs.toFixed(2)}" text-anchor="middle" fill="${INK}"${styled(x.id,faceAttr)}>${esc(x.t||"Text")}</text>`}
    return body?`<g data-obj="${x.id}"${tf}>${body}</g>`:""}).join("")}
/* what the barcode holds on the first label; per-label kinds change on every label */
function barcodeSpec(type,src,c){
  const need=(cond,msg)=>cond?null:msg;
  if(type==="upca"){const e=c.code.empty?null:need(c.code.ok&&c.code.upc,"UPC-A needs a 12-digit UPC. For a 13-digit number choose EAN-13.");return{kind:"upca",data:c.code.ok&&c.code.upc?c.code.upc:"000000000000",err:e,errField:"bctype",ph:!(c.code.ok&&c.code.upc)}}
  if(type==="ean13"){const e=c.code.empty?null:need(c.code.ok&&c.code.ean,"EAN-13 cannot hold a GTIN-14 that starts with 1-9. Use Data Matrix or QR.");return{kind:"ean13",data:c.code.ok&&c.code.ean?c.code.ean:"0000000000000",err:e,errField:"bctype",ph:!(c.code.ok&&c.code.ean)}}
  const per=src==="serial"||src==="epc"||src==="link"||src==="gs1";
  let data="",gs1=false,err=null,ph=false,errField=null;
  if(src==="item"){data=c.item;ph=!c.itemReal}
  else if(src==="code"){data=c.code.ok?c.code.shown:"000000000000";ph=!c.code.ok}
  else if(src==="serial"){data=c.first?c.firstSerial:"0";ph=!c.first}
  else if(src==="epc"){data=c.first?c.first.hex:"000000000000000000000000";ph=!c.first}
  else if(src==="text"){data=c.text;if(!data){data="TEXT";ph=true;err="Enter the barcode text";errField="bctext"}}
  else if(src==="link"||src==="gs1"){
    if(c.fam!=="sgtin"){err="GTIN + serial needs an SGTIN scheme. Pick another barcode content.";errField="bcsrc"}
    const g=c.code.ok?c.code.g14:"00000000000000",ser=c.first?c.firstSerial:"0";ph=!(c.code.ok&&c.first);
    if(src==="link")data=`https://id.gs1.org/01/${g}/21/${encodeURIComponent(ser)}`;else{data=`01${g}21${ser}`;gs1=true}}
  if(type==="c128"&&!code128Modules(data)){err="Code 128 can only hold plain keyboard characters";errField=src==="text"?"bctext":"bcsrc";data="?"}
  return{kind:type,data,gs1,err,errField,per,ph}}
/* The numbers under a barcode can have a size of their own (`key` is the item on the label). draw.size gives the text size to
   lay out with: the picked one, or `ds`, and never so big that the digits touch or the text is wider than the bars. */
function codeDrawer(spec,notes,key){
  const picked=((key&&_styles[key])||{}).s*PT||0;
  const c128=m=>{const bits=code128Modules(spec.data)||"",mm=Math.min(109*m/bits.length,1.2*m);return{bits,mm,bw:bits.length*mm}};
  const draw=(cx,y,h,ds,m,gp)=>{
    const g=gp??3.4*m,tot=h+g+0.72*ds;
    if(spec.kind==="upca"){notes.xdim=m;return barcode(cx,y,h,spec.data,ds,m,gp,!!picked)}
    if(spec.kind==="ean13"){notes.xdim=m;return barcodeEAN(cx,y,h,spec.data,ds,m,gp)}
    if(spec.kind==="c128"){const {bits,mm,bw}=c128(m),x=cx-bw/2;notes.xdim=mm;
      let fs=0.8*ds;const tw=meas(spec.data,fs,FONT);if(tw>bw)fs=Math.max(3,fs*bw/tw);
      return barsSvg(x,y,bits,mm,h+g*0.5)+`<text x="${cx.toFixed(2)}" y="${(y+tot).toFixed(2)}" font-size="${fs.toFixed(2)}" text-anchor="middle" fill="${INK}">${esc(spec.data)}</text>`}
    const G=spec.kind==="qr"?qrMatrix(spec.data):dataMatrix(spec.data,spec.gs1);
    if(!G){notes.tooLong=true;return""}
    const q=spec.kind==="qr"?2:1;notes.xdim=tot/(G.length+2*q);notes.cells=G.length;
    return matrixSvg(G,cx-tot/2,y,tot,q)};
  draw.size=(ds,m,H)=>{
    if(spec.kind==="qr"||spec.kind==="dm")return ds;            // nothing readable is printed with these
    const part=spec.kind==="c128"?0.8:1,most=part===1?12*m:Math.min(c128(m).bw/meas(spec.data,1,FONT),0.35*H);
    const fs=picked?Math.min(picked,most):part===1?ds:Math.min(part*ds,Math.max(3,most));
    notes.digits={pt:fs/PT,max:most/PT};
    return picked?fs/part:ds};
  return draw}

/* ---------- the spec: the prototype's own format, plus the fields Job Manager adds ---------- */
const parseJ=(s,def)=>{try{const v=JSON.parse(s||"null");return v??def}catch(e){return def}};
const FIELD_DEFAULTS={customer:"",ref:"",qty:"",desc:"",item:"",upc:"",bctype:"upca",bcsrc:"",bctext:"",scheme:"SGTIN-96",filter:"1",gcp:"",plen:"",
  ssccext:"0",assettype:"",hexprefix:"",epcbits:"96",serfmt:"hex",sertext:"",serial:"26000000001",notes:"",inlay:"",orient:"1",epcmark:"tm",offs:"",xtra:"",cw:"",ch:"",
  clientcode:"",dmnumber:"N/A",locking:"",printcolor:"Black",printhex:"",printribbon:"",font:"",
  sty:"",killpw:"",accesspw:"",fontsize:"",printmethod:"",speed:"",darkness:"",rewind:"",human:""};
const CHECK_KEYS=["sd","sn","su","sb","nsDesc","nsItem","nsUpc","nsPlen","nsPfx","shownotes"];
/* locked or not, and whether that can still be changed. */
const LOCKING=["Permalock","Locked","Not locked","Permanently unlocked"];
/* how the labels come off the roll: the print on the outside or the inside of it, and the edge that leads. Words, not the
   position numbers (1 to 8), because shops number them differently */
const REWIND=["out","in"].flatMap(w=>["top","bottom","right","left"].map(e=>`Wound ${w}, ${e} edge first`));
const rewindOf=t=>{const w=/\b(out|in)/i.exec(t),e=/\b(top|bottom|right|left)\b/i.exec(t);return w&&e?`Wound ${w[1].toLowerCase()}, ${e[1].toLowerCase()} edge first`:""};
/* a kill or access password as it is written to the tag: 8 hex digits, "" when there is none, null when it can't be one */
const cleanPassword=t=>{const p=String(t||"").replace(/[\s-]/g,"").replace(/^0x/i,"").toUpperCase();return!p||/^[0-9A-F]{8}$/.test(p)?p:null};
const showChecks=p=>({sd:!!p.d,sn:!!p.n,su:!!p.u,sb:!!p.b});
function newSpec(size){const s=SIZES.find(x=>x.k===size)||SIZES[0],checks={};CHECK_KEYS.forEach(k=>checks[k]=false);
  return{v:2,size:s.k,fields:{...FIELD_DEFAULTS,inlay:s.inlay,epcmark:s.epc},checks:Object.assign(checks,showChecks(PRESETS(s.k,1)))}}
/* a saved or opened spec with every field present and nothing unknown in it. Throws when it isn't a spec at all. */
function cleanSpec(s){
  if(!s||typeof s!=="object"||!s.fields||typeof s.fields!=="object")throw new Error("Not a label spec");
  const out=newSpec(s.size);
  Object.keys(FIELD_DEFAULTS).forEach(k=>{if(s.fields[k]!=null)out.fields[k]=String(s.fields[k])});
  CHECK_KEYS.forEach(k=>{if(s.checks&&k in s.checks)out.checks[k]=!!s.checks[k]});
  /* Before v2, UPC labels always used filter 1, whatever was left in the field. */
  if(!(s.v>=2)&&(SCHEMES[out.fields.scheme]||SCHEMES["SGTIN-96"]).fam==="sgtin")out.fields.filter="";
  if(!EPC_VEC[out.fields.epcmark]&&out.fields.epcmark!=="none")out.fields.epcmark=SIZES.find(x=>x.k===out.size).epc;
  if(out.fields.orient!=="2")out.fields.orient="1";
  if(out.fields.locking&&!LOCKING.includes(out.fields.locking))out.fields.locking="";
  out.fields.rewind=rewindOf(out.fields.rewind);
  if(!isPantone(out.fields.printcolor))out.fields.printhex=out.fields.printribbon="";
  if(!LABEL_FONTS.includes(out.fields.font))out.fields.font="";
  const sty=readStyles(out.fields.sty);out.fields.sty=Object.keys(sty).length?JSON.stringify(sty):"";
  return out}
/* hand moves: {item: [dx,dy] or [dx,dy,scale,originX,originY]}. They go into the drawing unescaped, so only numbers get through. */
const isOff=o=>Array.isArray(o)&&(o.length===2||o.length===5)&&o.every(n=>n!==""&&n!==null&&typeof n!=="boolean"&&Number.isFinite(+n));
function readOffs(text){const o=parseJ(text,{}),out={};
  if(o&&typeof o==="object"&&!Array.isArray(o))for(const k of Object.keys(o))if(/^(desc|item|upc|bc|epc|x\d+)$/.test(k)&&isOff(o[k]))out[k]=o[k].map(Number);
  return out}
/* {item: {b, i, u, f}}, only for items that differ from the label's own text. For a barcode, {s}: the size of its numbers in points */
function readStyles(text){const o=parseJ(text,{}),out={};
  if(o&&typeof o==="object"&&!Array.isArray(o))for(const k of Object.keys(o)){const v=o[k];if(!/^(desc|item|upc|bc|x\d+)$/.test(k)||!v||typeof v!=="object")continue;
    const y={};if(/^(bc|x\d+)$/.test(k)&&+v.s>=0.5&&+v.s<=60)y.s=+v.s;
    if(k!=="bc")["b","i","u"].forEach(n=>{if(v[n])y[n]=1});if(k!=="bc"&&(LABEL_FONTS.includes(v.f)||TEXT_FONTS.includes(v.f)))y.f=v.f;
    if(Object.keys(y).length)out[k]=y}
  return out}
/* the licensed fonts a label needs from the host PC */
const fontsUsed=spec=>[...new Set([spec.fields.font,...Object.values(readStyles(spec.fields.sty)).map(y=>y.f)])].filter(f=>LABEL_FONTS.includes(f));
const isPicture=src=>/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(src||"");
function readXtra(text){const a=parseJ(text,[]);
  return(Array.isArray(a)?a:[]).filter(x=>x&&/^x\d+$/.test(x.id)&&["desc","item","upc","bc","epc","img"].includes(x.k)&&(x.k!=="img"||isPicture(x.src)))
    .map(x=>{const y={id:x.id,k:x.k,t:String(x.t??""),ty:x.ty in BC_NAMES?x.ty:""};if(x.k==="img"){y.src=x.src;y.ar=+x.ar>0?+x.ar:1}return y})}

/* ---------- render: work out the encoding, draw the label, check everything ----------
   An issue is {lv:"bad"|"warn"|"ok", text, step, field}. step says which step it belongs to; field is the input to fix. */
const fmtBig=v=>BigInt(v).toLocaleString("en-US");
const iss=(lv,text,step,field)=>({lv,text,step,field:field||null});
function sizeOf(spec){const s={...(SIZES.find(x=>x.k===spec.size)||SIZES[0])};
  if(s.custom){const w=parseFloat(spec.fields.cw),h=parseFloat(spec.fields.ch);s.bad=!(w>=1&&w<=8&&h>=0.5&&h<=6);
    s.w=w>=1&&w<=8?Math.round(w*1000)/1000:2;s.h=h>=0.5&&h<=6?Math.round(h*1000)/1000:1}
  return s}
function readInputs(spec){
  const f=spec.fields,k=spec.checks,s=sizeOf(spec),W=Math.round(s.w*100*10)/10,H=Math.round(s.h*100*10)/10;
  const sch=SCHEMES[f.scheme]?f.scheme:"SGTIN-96",S=SCHEMES[sch],fam=S.fam,fl=FILTERS[fam]||[[0,"0"]];
  const bct=f.bctype in BC_NAMES?f.bctype:"upca",src=BC_SRC[bct]||[];
  const show={d:!!k.sd,n:!!k.sn,u:!!k.su,b:!!k.sb},v=matchV(s.k,show);
  return{f,shownotes:!!k.shownotes,s,W,H,sch,S,fam,show,v,lcode:`${s.k}${v||"-C"}`,off:readOffs(f.offs),xtra:readXtra(f.xtra),epcmark:EPC_VEC[f.epcmark]||f.epcmark==="none"?f.epcmark:s.epc,
    un:{desc:!!k.nsDesc,item:!!k.nsItem,upc:!!k.nsUpc,plen:!!k.nsPlen,pfx:!!k.nsPfx},
    bct,bcs:src.some(o=>o[0]===f.bcsrc)?f.bcsrc:(src[0]||[""])[0],twoD:bct==="qr"||bct==="dm",
    /* the first in the list unless one was picked: for SGTIN that is 1 (item at checkout) */
    filter:fl.some(o=>String(o[0])===f.filter)?+f.filter:fl[0][0],
    desc:f.desc.trim(),item:f.item.trim(),code:parseCode(k.nsUpc?"":f.upc)}}
/* company prefix, EPC plan, first and last tag, barcode content */
/* roughly how many lines the notes take on the proof, and how many fit under its other rows at their smallest size
   (proof_pdf.py, _row_size) with room left for the drawing */
const noteRoom=(rows,roll)=>Math.max(0,Math.min(20,Math.floor((6.05-roll-0.195*rows.reduce((n,x)=>n+Math.max(1,Math.ceil(x[1].length/50)),0))/0.178)));
const noteLines=t=>t.trim()?t.trim().split("\n").reduce((n,l)=>n+Math.max(1,Math.ceil(l.length/85)),0):0;
function workOutEncoding(c,issues,open){
  const {f,fam,un,code,show,bct}=c,hints=c.hints={};
  c.bcNeedsCode=show.b&&(bct==="upca"||bct==="ean13"||(bct in BC_SRC&&["code","link","gs1"].includes(c.bcs)));
  c.needCode=fam==="sgtin"||show.u||c.bcNeedsCode;
  hints.upc=code.msg||(c.needCode?"":"Not needed for this scheme unless it prints.");
  if(un.upc){if(c.needCode)open.push("UPC / EAN")}
  else if(code.bad)issues.push(iss("bad",code.bad,1,"upc"));
  else if(code.empty&&c.needCode)issues.push(iss("bad","UPC is needed",1,"upc"));
  if(!f.customer.trim())issues.push(iss("bad","Customer name is needed",3,"customer"));
  /* a proof is for the label, not for one run of it, so the count can wait for the job */
  if(!(+f.qty>=1))issues.push(iss("warn","No number of labels entered",3,"qty"));
  if(!f.ref.trim())issues.push(iss("warn","No PO or reference entered",3,"ref"));
  if(!show.d&&!show.n&&!show.u&&!show.b)issues.push(iss("bad","Nothing is selected to print on the label",1));
  if(show.d&&!c.desc){if(un.desc)open.push("Item description");else issues.push(iss("bad","Item description is needed, and it prints",1,"desc"))}
  if(show.n&&!c.item){if(un.item)open.push("Item number");else issues.push(iss("bad","Item number is needed, and it prints",1,"item"))}
  if((!show.d||c.desc)&&un.desc)open.push("Item description");
  if((!show.n||c.item)&&un.item)open.push("Item number");
  if(!show.n&&c.item)issues.push(iss("ok","Item number is not printed on this label.",1));
  if(!LOCKING.includes(f.locking))issues.push(iss("bad","Choose the locking status",2,"locking"));
  [["killpw","kill"],["accesspw","access"]].forEach(([k,n])=>{if(cleanPassword(f[k])===null)issues.push(iss("bad",`The ${n} password must be 8 hex digits (0-9, A-F)`,2,k))});
  if(!f.rewind)issues.push(iss("warn","No rewind orientation picked, so the proof won't show how the labels come off the roll",2,"rewind"));
  if(f.locking==="Locked"&&/^0*$/.test(cleanPassword(f.accesspw)??"x"))issues.push(iss("warn","Locked with no access password: any reader can unlock the tag",2,"accesspw"));

  const qty=BigInt(Math.min(1e12,Math.max(1,Math.floor(+f.qty||1)))),serRaw=f.serial.trim(),serialOk=/^\d+$/.test(serRaw),serial=serialOk?BigInt(serRaw):0n;
  Object.assign(c,{qty,serialOk,serial});
  if(!serialOk)issues.push(iss("bad","Starting serial must be a whole number",2,"serial"));
  let pf={ok:false,plen:0,prefix:"",fromPrefix:false,hint:"",hintClass:"",issues:[]};
  if(fam!=="pfx"){
    pf=prefixCheck(f.gcp,fam==="sgtin"&&code.ok?code.g14:"",fam==="sgtin"?(+f.plen||0):0,un.plen,fam==="sgtin");
    pf.issues.forEach(i=>issues.push(iss(i[0],i[1],2,/length/.test(i[1])?"plen":"gcp")));
    if(un.plen)open.push("GS1 company prefix");
  }else if(un.pfx)open.push("Customer EPC prefix");
  c.pf=pf;hints.gcp=pf.hint;hints.gcpClass=pf.hintClass;
  hints.assettype=pf.plen?(12-pf.plen?`${12-pf.plen} digits with a ${pf.plen}-digit prefix.`:"Leave empty with a 12-digit prefix."):"Its length depends on the company prefix.";
  const o=c.o={filter:c.filter,plen:pf.plen,prefix:pf.prefix,gtin14:code.ok?code.g14:"",serText:f.sertext,ext:f.ssccext.trim()||"0",
    assetType:f.assettype.replace(/\D/g,""),hexPrefix:f.hexprefix.replace(/\s/g,""),bits:f.epcbits==="128"?128:96,fmt:f.serfmt};
  let plan=null,first=null,last=null;
  const ready=fam==="pfx"?!un.pfx&&!!o.hexPrefix:pf.ok&&(fam!=="sgtin"||code.ok);
  if(fam==="pfx"&&!un.pfx&&!o.hexPrefix)issues.push(iss("bad","Customer EPC prefix is needed",2,"hexprefix"));
  if(ready){plan=epcPlan(c.sch,o);if(!plan.ok){issues.push(iss("bad",plan.err,plan.field==="upc"?1:2,plan.field));plan=null}}
  if(plan&&serialOk){const end=serial+qty-1n;
    if(end>plan.max)issues.push(iss("bad",`Serial range runs past this scheme's limit of ${fmtBig(plan.max)}`,2,"serial"));
    else{first=plan.make(serial);last=plan.make(end)}}
  hints.hexprefix=fam==="pfx"&&plan?`${plan.room} hex digits are left for the serial (up to ${fmtBig(plan.max)}).`:"";
  hints.split=fam==="sgtin"&&code.ok&&pf.plen?{plen:pf.plen,prefix:code.g14.slice(1,1+pf.plen),ref:code.g14[0]+code.g14.slice(1+pf.plen,13)}:null;
  Object.assign(c,{plan,first,last,firstSerial:first?(first.ser??serial.toString()):""});
  c.bspec=show.b?barcodeSpec(bct,c.bcs,{code,item:c.item||"Item number",itemReal:!!c.item,text:f.bctext.trim(),first,firstSerial:c.firstSerial,fam}):null;
  if(c.bspec&&c.bspec.err)issues.push(iss("bad",c.bspec.err,1,c.bspec.errField));
  hints.barcode=c.bspec?(c.bspec.err||(c.bspec.per?"Changes on every label. The preview shows the first one.":"")):"";
}
/* draw the label art, and the checks that need the drawing (text size, bar width) */
function drawLabel(c,issues){
  const {s,W,H,show,off,code,bspec,bct}=c,notes={};
  if(Object.keys(off).length)issues.push(iss("ok","Some items were moved or resized by hand on this label.",1));
  const f={off,desc:c.desc||"Item description",item:c.item||"Item number",upc:code.ok?code.shown:"000000000000",epc:c.epcmark,code:bspec?codeDrawer(bspec,notes,"bc"):null};
  const xc={code,item:c.item||"Item number",itemReal:!!c.item,first:c.first,firstSerial:c.firstSerial,fam:c.fam,epcmark:c.epcmark,digits:{}};
  const xbc=c.xtra.filter(x=>x.k==="bc").map(x=>barcodeSpec(x.ty||"c128","text",{...xc,text:x.t}));
  /* anything printed from a placeholder (no real value yet) is listed, and Make PDF refuses until it is filled in */
  c.ph=[show.d&&!c.desc&&"description",show.n&&!c.item&&"item number",show.u&&!code.ok&&"UPC",((bspec&&bspec.ph)||xbc.some(b=>b.ph))&&"barcode",
    c.xtra.some(x=>["desc","item","upc"].includes(x.k)&&!x.t.trim())&&"added text"].filter(Boolean);
  const inner=makeArt(s.k,show,W,H,f,notes)+extraArt(c.xtra,off,W,H,xc);
  c.inner=inner;c.digits=notes.digits?{bc:notes.digits,...xc.digits}:xc.digits;
  const qrWait=!qrLib()&&(c.bct==="qr"&&show.b||c.xtra.some(x=>x.k==="bc"&&x.ty==="qr"));
  if(qrWait)issues.push(iss("bad","The QR code part of the builder has not loaded. Reload the page.",1,"bctype"));
  if(!notes.L&&notes.shrink<1){issues.push(iss(notes.shrink<0.7?"warn":"ok",`Long text is reduced to ${Math.round(notes.shrink*100)}% of the standard size${notes.shrink<0.7?", which may be hard to read. Shorten it or choose a larger label.":"."}`,1,notes.shrink<0.7?"desc":null))}
  if(notes.L){const n=notes.L;
    if(n.over||n.minPt<3)issues.push(iss("warn",`Text had to drop to ${n.minPt.toFixed(1)} pt to fit. Shorten the description or use a larger label.`,1,"desc"));
    else if(n.minPt<4.95)issues.push(iss("ok",`Text reduced to ${n.minPt.toFixed(1)} pt to fit (L labels start at 5 pt).`,1));
    else if(n.descLines>1)issues.push(iss("ok","Description wraps to 2 lines at 5 pt.",1));
    else issues.push(iss("ok","All text at 5 pt.",1))}
  if(bspec){
    const xdim=notes.xdim*((off.bc&&off.bc[2])||1);
    if(notes.tooLong&&!qrWait)issues.push(iss("bad",`${BC_NAMES[bct]} cannot hold that much text`,1,bct in BC_SRC?"bcsrc":"bctype"));
    /* drawing units are 1/100 inch: narrowest bar (or 2D cell) under 7.5 mil (10 mil for 2D) will not print or scan reliably */
    else if(notes.xdim&&xdim<(c.twoD?1:0.75))issues.push(iss("warn",`${BC_NAMES[bct]} ${c.twoD?"cells":"bars"} are ${(xdim*10).toFixed(1)} mil here, too small to scan reliably. Use a larger label or shorter content.`,1));
    if(bspec.per&&!bspec.err)issues.push(iss("ok","The barcode shown is the first label's; it changes on every label.",1))}
  c.xtra.filter(x=>x.k==="bc").forEach((x,i)=>{const b=xbc[i],n={};if(!b.ph&&!b.err)codeDrawer(b,n)(0,0,18,7,1,2);
    const t=b.err||(n.tooLong&&!qrWait?`${BC_NAMES[x.ty||"c128"]} cannot hold that much text`:"");if(t)issues.push(iss("bad",`Added barcode: ${t}`,1))});
  const pc=c.f.printcolor.trim(),print=printOf(c.f);
  if(print.light)issues.push(iss("ok",`${pc} print is drawn on gray so that it can be seen`,1,"printcolor"));
  if(!print.listed)issues.push(iss("warn",`${pc} is not a listed print color, so the label is drawn in black`,1,"printcolor"));
  else if(!print.reads&&(bspec||xbc.length))issues.push(iss("warn",`A ${isPantone(pc)?pc:pc.toLowerCase()} barcode may not scan. Test a printed label first.`,1,"printcolor"));
  if(isPantone(pc)&&!c.f.printribbon)issues.push(iss("warn",`No ribbon is picked for ${pc}. Press Edit under Print color to pick one.`,1,"printcolor"));
  if(f.epc==="none")issues.push(iss("warn","No EPC mark on this label",1));
  if(s.custom)issues.push(s.bad?iss("bad","Custom size must be 1 to 8 in wide and 0.5 to 6 in tall",1,"cw"):iss("warn",`Custom size ${s.w} x ${s.h} in: the layout is automatic, so check the preview and confirm the inlay fit with the encoding team.`,1));
}
/* spec -> {inner, W, H, lcode, encoding, issues, open, placeholders} and what the form shows beside its fields.
   W and H are in 1/100 inch; inner is the label's SVG content without the antenna. */
function render(spec){
  const c=readInputs(spec),issues=[],open=[];
  workOutEncoding(c,issues,open);
  _face=faceOf(spec.fields.font);_styles=readStyles(spec.fields.sty);setPrint(printOf(spec.fields));
  try{drawLabel(c,issues)}finally{_face=FONT;_styles={};setPrint()}
  const r={inner:c.inner,W:c.W,H:c.H,lcode:c.lcode,encoding:c.first?{first:c.first,last:c.last,plan:c.plan}:null,issues,open,placeholders:c.ph,
    onGray:printOf(spec.fields).light,flip:isFlipped(spec),v:c.v,show:c.show,size:c.s,fam:c.fam,scheme:c.sch,filter:c.filter,bcsrc:c.bcs,plen:c.pf.plen,fromPrefix:c.pf.fromPrefix,prefix:c.pf.prefix,
    code:c.code,opts:c.o,serial:c.serialOk?c.serial.toString():null,firstSerial:c.firstSerial,off:c.off,xtra:c.xtra,digits:c.digits,hints:c.hints};
  if(c.shownotes){const fit=noteRoom([...pdfRows(spec,r),...(productionDetails(spec,r)||{rows:[]}).rows],rollSize(spec,r).VH/100+0.1);
    if(noteLines(spec.fields.notes)>fit)issues.push(iss("bad",`The notes are too long to fit on the proof. About ${fit} lines fit. Shorten them or untick the box.`,2,"notes"))}
  return r}
const usesQr=spec=>(!!spec.checks.sb&&spec.fields.bctype==="qr")||readXtra(spec.fields.xtra).some(x=>x.k==="bc"&&x.ty==="qr");

/* ---------- the proof: the label with its antenna and sizes, and the rows under it ---------- */
/* an SVG drawing's own size in 1/100 inch, when it gives one in mm */
function drawnSize(href){const m=/^data:image\/svg\+xml;base64,([A-Za-z0-9+/=]+)$/.exec(href||"");if(!m)return null;
  let tag="";try{tag=(/<svg\b[^>]*>/.exec(atob(m[1]))||[""])[0]}catch(_){return null}
  const mm=k=>+((new RegExp(`\\s${k}="([\\d.]+)mm"`).exec(tag)||[])[1]||0)/25.4*100,w=mm("width"),h=mm("height");
  return w&&h?{w,h}:null}
/* Inlay orientation: "1" is the normal way, as the inlay is drawn. "2" is flipped: upside down, a half turn. */
const isFlipped=spec=>spec.fields.orient==="2";
const placementLine=spec=>"TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL."+(isFlipped(spec)?"":" TAG ORIENTATION MAY VARY.");
/* the antenna, centred: at its real size when the drawing gives one that fits the label, else fitted. An inlay with no
   drawing yet is a plain dashed outline */
function antenna(W,H,href,onGray,flip){const m=Math.min(6,H*0.08),real=drawnSize(href),fits=real&&real.w<=W&&real.h<=H,w=fits?real.w:W-2*m,h=fits?real.h:H-2*m;
  const box=`x="${((W-w)/2).toFixed(2)}" y="${((H-h)/2).toFixed(2)}" width="${w.toFixed(2)}" height="${h.toFixed(2)}"`,turn=flip?` transform="matrix(-1 0 0 -1 ${W} ${H})"`:"";
  return href&&/^data:image\/(png|svg\+xml);base64,[A-Za-z0-9+/=]+$/.test(href)
    ?`<image class="antenna" href="${href}" ${box} opacity="${onGray?0.45:0.15}" preserveAspectRatio="xMidYMid meet" pointer-events="none"${turn}/>`
    :`<rect class="antenna" ${box} rx="3" fill="none" stroke="#9aa3ad" stroke-width="0.8" stroke-dasharray="4 3" pointer-events="none"${turn}/>`}
/* the label's content with the antenna between its white background and the print */
function artInner(r,href){const cut=r.inner.indexOf("/>")+2;return r.inner.slice(0,cut)+antenna(r.W,r.H,href,r.onGray,r.flip)+r.inner.slice(cut)}
const num=n=>String(Math.round(n*1000)/1000);
/* fontCss: the label font's @font-face, for the PDF */
function proofArt(r,href,fontCss){
  const {W,H}=r,L=56,T=26,VW=W+2*L,VH=H+T+8,a="#444",mm=x=>(x*25.4).toFixed(1);
  const line=(x1,y1,x2,y2)=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${a}" stroke-width="0.7"/>`;
  const tip=(x,y,dx,dy)=>`<path d="M${x} ${y}l${-4*dx-1.6*dy} ${-4*dy-1.6*dx}l${3.2*dy} ${3.2*dx}z" fill="${a}"/>`;
  const text=(x,y,t,anchor)=>`<text x="${x}" y="${y}" font-size="8" text-anchor="${anchor}" fill="${a}">${t}</text>`;
  const x2=L+W,y2=T+H,ay=T-8,ax=x2+8,my=T+H/2;
  return`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${num(VW)} ${num(VH)}" width="${num(VW/100)}in" height="${num(VH/100)}in" font-family="${FONT}">${fontCss?`<style>${fontCss}</style>`:""}`
    +line(L,ay,x2,ay)+tip(x2,ay,1,0)+tip(L,ay,-1,0)+text(L+W/2,ay-5,`${num(r.size.w)} in (${mm(r.size.w)} mm)`,"middle")
    +line(ax,T,ax,y2)+tip(ax,y2,0,1)+tip(ax,T,0,-1)+text(ax+5,my-1,`${num(r.size.h)} in`,"start")+text(ax+5,my+9,`(${mm(r.size.h)} mm)`,"start")
    +`<svg x="${L}" y="${T}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${artInner(r,href)}</svg></svg>`}
/* The roll picture under the label: the roll stands on its edge on the left and its labels run off to the right with the print
   facing you. Wound out, the strip leaves the front of the roll; wound in, it comes from behind and the roll shows the backing.
   The label on the curve of a wound-out roll is left blank. Sizes are in 1/100 inch at the proof's full width. */
const ROLL={VW:770,R:44,RY:9,GAP:6,TOP:20};
function rollSize(spec,r){
  if(!spec.fields.rewind)return{VH:0};
  const side=/top|bottom/.test(spec.fields.rewind),a0=side?r.H:r.W,c0=side?r.W:r.H,s=Math.min(78/c0,190/a0);
  return{s,a:a0*s,c:c0*s,w:c0*s+8,VH:ROLL.TOP+4*ROLL.RY+c0*s+8+4}}
function rollArt(spec,r,fontCss,id="roll-label"){
  const t=spec.fields.rewind;if(!t)return"";
  const {VW,R,RY,GAP,TOP}=ROLL,{s,a,c,w,VH}=rollSize(spec,r),out=/ out,/.test(t),edge=/(top|bottom|right|left) edge/.exec(t)[1];
  const turn={top:90,bottom:-90,right:0,left:180}[edge],pitch=a+GAP,n=Math.max(2,Math.min(5,Math.floor(330/pitch)));
  const LINER="#e6dcc3",LINE="#555",x0=(VW-(2*R+n*pitch+190))/2,cx=x0+R,end=cx+R+n*pitch,y=TOP+RY,sy=out?y+RY:y-RY,p=v=>v.toFixed(2);
  let labels="";
  for(let x=end-pitch+GAP/2;x>(out?cx-1:cx);x-=pitch)labels+=`<use href="#${id}" transform="translate(${p(x+a/2)} ${p(sy+w/2)}) rotate(${turn}) scale(${s.toFixed(4)}) translate(${-r.W/2} ${-r.H/2})"/>`;
  const strip=`<path d="M${p(cx)} ${p(sy)}H${p(end)}v${p(w)}H${p(cx)}" fill="${LINER}" stroke="${LINE}" stroke-width="0.8"/>${labels}`;
  const ring=k=>`<ellipse cx="${p(cx)}" cy="${p(y)}" rx="${p(R*k)}" ry="${p(RY*k)}" fill="${k<0.4?"#8a7a5c":"none"}" stroke="${LINE}" stroke-width="0.6"/>`;
  const roll=`<path d="M${p(cx-R)} ${p(y)}v${p(w)}a${R} ${RY} 0 0 0 ${2*R} 0v${p(-w)}z" fill="${LINER}" stroke="${LINE}" stroke-width="0.8"/>`
    +(out?`<path d="M${p(cx-0.88*R)} ${p(y+4+0.475*RY)}A${R} ${RY} 0 0 0 ${p(cx-GAP/2)} ${p(sy+4)}v${p(c)}A${R} ${RY} 0 0 1 ${p(cx-0.88*R)} ${p(y+4+0.475*RY+c)}z" fill="#fff" stroke="${LINE}" stroke-width="0.5"/>`:"")
    +`<ellipse cx="${p(cx)}" cy="${p(y)}" rx="${R}" ry="${RY}" fill="#f4efe2" stroke="${LINE}" stroke-width="0.8"/>${[0.86,0.72,0.58,0.36].map(ring).join("")}`;
  const ax=end+12,ay=sy+w/2,say=(dy,words,b)=>`<text x="${p(ax+48)}" y="${p(ay+dy)}" font-size="12"${b?' font-weight="700"':""} fill="#000">${words}</text>`;
  return`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${VW} ${num(VH)}" width="${num(VW/100)}in" height="${num(VH/100)}in" font-family="${FONT}">${fontCss?`<style>${fontCss}</style>`:""}`
    +`<defs><g id="${id}">${r.inner}</g></defs><text x="${VW/2}" y="12" font-size="12" font-weight="700" text-anchor="middle" fill="#000">HOW THE LABELS COME OFF THE ROLL</text>`
    +(out?roll+strip:strip+roll)
    +`<path d="M${p(ax)} ${p(ay)}h32m-9 -7l9 7l-9 7" fill="none" stroke="#000" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>`
    +say(-3,`${edge[0].toUpperCase()+edge.slice(1)} edge first`,true)+say(12,out?"Print on the outside":"Print on the inside")+`</svg>`}
/* [[label, value], ...] in the order of the MCC proof. The print color shows in the drawing, and by name in productionDetails. */
function pdfRows(spec,r){
  const f=spec.fields,e=r.encoding,or=v=>v||"-",code=r.code;
  const rows=[["Customer",or(f.customer.trim())],
    code.ok?[{"UPC-A":"UPC Number","EAN-13":"EAN Number","GTIN-14":"GTIN Number"}[code.kind],code.shown]:["Item",or(f.item.trim()||f.desc.trim())],
    ["Datamatrix Number",f.dmnumber.trim()||"N/A"],
    ["Data Format",r.fam==="pfx"?`Customer prefix + serial, ${r.opts.bits}-bit`:r.scheme]];
  if(r.fam==="pfx")rows.push(["Customer EPC Prefix",or(r.opts.hexPrefix.toUpperCase())]);
  else rows.push(["Company Prefix",or(r.prefix)]);
  if(r.fam==="sgtin")rows.push(["Item Reference",e?e.plan.ir:"-"]);
  if(r.fam==="sscc")rows.push(["Extension Digit",r.opts.ext]);
  if(r.fam==="grai")rows.push(["Asset Type",or(r.opts.assetType)]);
  rows.push([{sscc:"Initial Serial Reference",giai:"Initial Asset Reference"}[r.fam]||"Initial Serial No",or(r.firstSerial)],
    ["EPC Hex Value",e?e.first.hex:"-"],["Locking Status",or(f.locking)]);
  if(r.fam!=="pfx")rows.push(["Filter Value",String(r.filter)]);
  return rows}
/* What goes under those rows: {rows, notes}, or null when there is nothing. Rows are how the tags are printed and
   locked, and only the ones filled in; notes only when ticked. */
function productionDetails(spec,r){
  const f=spec.fields,t=k=>f[k].trim(),pw=k=>cleanPassword(f[k])??t(k);
  const rows=[["Kill Password",pw("killpw")],["Access Password",pw("accesspw")]].filter(x=>x[1]);
  const set=[["Font Type and Size",t("fontsize")],["Print",t("printmethod")],["Printer Speed",t("speed")],["Printer Darkness",t("darkness")],["Human Readable",t("human")]];
  if(isFlipped(spec))rows.push(["Inlay Orientation","2 (flipped)"]);
  if(t("printcolor")&&t("printcolor")!=="Black")rows.push(["Print Color",t("printcolor")]);
  if(t("rewind"))rows.push(["Rewind Orientation",t("rewind")]);
  if(set.some(x=>x[1])){
    if(!set[4][1])set[4][1]=[r.show.d&&"Item description",r.show.n&&"Item number",r.show.u&&"UPC / EAN"].filter(Boolean).join(", ")||"None";
    rows.push(...set.filter(x=>x[1]))}
  const notes=spec.checks.shownotes?f.notes.trim():"";
  return rows.length||notes?{rows,notes}:null}

return{placementLine,EPC_VEC,SIZES,INLAYS,INLAY_SIZE,VARS,SCHEMES,FILTERS,PRESETS,BC_NAMES,BC_SRC,LOCKING,REWIND,LABEL_FONTS,TEXT_FONTS,FONT,PT,layoutName,esc,offTf,
  parseCode,epcPlan,setMeasurer,setQr,usesQr,
  newSpec,cleanSpec,showChecks,cleanPassword,readStyles,fontsUsed,render,artInner,proofArt,rollArt,pdfRows,productionDetails};
});
