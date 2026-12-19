/* visi a33c73865b6911dc2fb98b63017af10dca7442cb (github.com/joshkim456/visi) – MIT License, Copyright (c) 2026 joshkim456. Gebaut mit extras/visi/bauen.sh */
(()=>{var sr=Object.defineProperty,ir=Object.defineProperties;var lr=Object.getOwnPropertyDescriptors;var en=Object.getOwnPropertySymbols;var ur=Object.prototype.hasOwnProperty,hr=Object.prototype.propertyIsEnumerable;var tn=(e,t,o)=>t in e?sr(e,t,{enumerable:!0,configurable:!0,writable:!0,value:o}):e[t]=o,w=(e,t)=>{for(var o in t||(t={}))ur.call(t,o)&&tn(e,o,t[o]);if(en)for(var o of en(t))hr.call(t,o)&&tn(e,o,t[o]);return e},S=(e,t)=>ir(e,lr(t));var an={fur:.4,flow:.2,ballSize:.7,spikeSize:1.3,waveLength:.6,spins:2,chin:.45,glow:.7,soft:.5},Bt=.45,rn=.3,nt=.3,sn=.1,_t={height:.92,width:1.15},ke=[[.74,.6,.8],[.74,.4,.62],[.94,.36,.5],[.96,.4,.4],[.97,.55,.22],[1,.9,.12]],on=[.97,.5,.13],nn=[1,.86,.25],Se=[{x:0,depth:.03,radius:.05,color:on},{x:-.25,depth:.03,radius:.035,color:nn},{x:.25,depth:.03,radius:.035,color:nn},{x:0,depth:.11,radius:.085,color:on},{x:-.62,depth:.21,radius:.12,color:[.64,.55,.84]},{x:.77,depth:.22,radius:.11,color:[.72,.64,.88]},{x:.3,depth:.25,radius:.085,color:[.8,.76,.42]},{x:-.53,depth:.33,radius:.13,color:[.5,.62,.86]},{x:.3,depth:.35,radius:.12,color:[.56,.82,.62]},{x:0,depth:.47,radius:.16,color:[.5,.82,.86]}],ln=.34,z={centre:{x:0,y:0},radius:.125,spikeGap:.045,spikeHeight:.2,pace:.78,ease:7,landing:6,spinPace:.6,spinLanding:5,wobbleHz:2.3,wobbleDamping:.17,wobblePush:.55,stirPush:.07,waveKnock:2.2,wavePace:[.8,1.5],waveGap:.2,eyeReach:.64,eyeRise:.2},Ot=.11,Ye={shut:30,open:12},It={x:.108,y:.048},un=.035,hn=.06,Dt={x:.03,y:.022},Be={swing:24,slide:.2,wander:.1},at={hz:3.1,damping:.3,kick:9},cn=.5,dn=.35,fn=1.15,pn=.022,mn=.5,bn=.6,rt=.155;var D=["calm","warm","curious","unsure","delighted","startled","angry","deflated","docile","disdainful","neutral"];function Ht(e,t){let[o,n,a]=e,r=.299*o+.587*n+.114*a,l=.596*o-.274*n-.322*a,u=.211*o-.523*n+.312*a,s=t*Math.PI/180,h=Math.cos(s)*l-Math.sin(s)*u,i=Math.sin(s)*l+Math.cos(s)*u,c=b=>Math.min(1,Math.max(0,b));return[c(r+.956*h+.621*i),c(r-.272*h-.647*i),c(r-1.106*h+1.703*i)]}var cr=[0,0,0,0,1,1,1,2,2,2],dr=[0,.12,.12,-.04,0,.1,-.08,.06,-.06,0];function Z(e,t,o){let n=[e,t,o];return cr.flatMap((a,r)=>n[a].map(l=>Math.min(1,Math.max(0,l+dr[r]))))}var oe={eyeWide:1,eyeTall:1,eyeTilt:0,eyeSize:1,uneven:0,lidTop:2,lidTopLean:0,lidBottom:2,lidBottomLean:0,glow:1,gazeX:0,gazeY:0},ne={headWide:1,headTall:1,shoulders:1,chin:0,sag:0,lift:0,nod:0,roll:0,lean:0,sprout:0,sproutAt:0,sproutSpread:.3,sproutTall:.08,sproutFat:.02,sproutBud:0,sproutBeat:4,sproutDroop:0,sproutCount:7,sproutUp:0,sproutJolt:0,fur:.5,furPace:.6,furLength:.6,furUp:0,furRag:1,furFine:1,furOften:.8,flowX:.5,flowY:.5,swirl:.2,flowPace:1,hue:0,hueTake:1,bounce:0,dart:0,tremble:0,pop:0},me={calm:S(w(w({},oe),ne),{ramp:[.2,.3,.78,.22,.42,.9,.26,.55,.96,.36,.68,.98,.5,.8,.99,.68,.9,1],body:Z([.55,.8,.98],[.36,.56,.94],[.34,.4,.86]),fur:.5,furPace:.6,furLength:.6}),warm:S(w(w({},oe),ne),{ramp:ke.flat(),body:Se.flatMap(e=>[...e.color]),eyeWide:1.18,eyeTilt:-19,eyeSize:1.12,lidBottom:.3,lidBottomLean:.2,headWide:1.05,headTall:.98,chin:.25,shoulders:1.02,sag:.012,nod:.04,roll:.06,lean:.02,pop:-.5,fur:.4,furPace:.4,furRag:.6,furFine:1.1,furOften:.5,furLength:.9,flowX:.2,flowY:.7,swirl:.3}),curious:S(w(w({},oe),ne),{ramp:[.72,.55,.96,.55,.55,.98,.4,.7,.98,.34,.86,.9,.46,.92,.7,.76,.96,.45],body:Z([.6,.94,.58],[.4,.78,.94],[.62,.56,.96]),eyeWide:1.05,eyeTall:1.14,eyeTilt:-13,eyeSize:1.1,uneven:.32,headTall:1.04,shoulders:.97,sag:-.008,lift:.01,nod:.03,roll:.24,lean:.04,pop:.5,fur:.9,furPace:1.1,furFine:.9,furOften:.7,furLength:.35,flowX:1.6,flowY:.3,swirl:.3}),unsure:S(w(w({},oe),ne),{ramp:[.74,.73,.8,.69,.66,.82,.66,.7,.78,.68,.77,.71,.74,.81,.64,.82,.83,.6],body:Z([.76,.8,.64],[.68,.7,.8],[.64,.66,.84]),eyeTall:.96,eyeTilt:-21,uneven:.12,lidTop:.7,lidTopLean:-.3,headWide:.98,headTall:.98,chin:.1,shoulders:.94,sag:.02,lift:-.01,nod:.03,roll:-.09,lean:-.02,dart:1,pop:-.3,fur:.8,furPace:.9,furRag:3,furFine:.9,furOften:.9,furLength:.22,flowX:-.6,flowY:.2,swirl:.9}),delighted:S(w(w({},oe),ne),{ramp:[1,.56,.76,1,.45,.6,1,.5,.4,1,.66,.25,1,.83,.2,1,.95,.36],body:Z([1,.86,.26],[1,.58,.36],[1,.48,.66]),eyeWide:1.25,eyeTall:1.1,eyeTilt:-25,eyeSize:1.28,lidBottom:.05,lidBottomLean:.3,headWide:1.1,headTall:1.02,chin:.4,shoulders:1.04,sag:-.03,lift:.02,nod:-.04,lean:.05,bounce:1,pop:1,fur:1.2,furPace:1.4,furRag:1.2,furFine:1.1,furOften:1,furLength:.7,furUp:1,flowX:.8,flowY:1.4,swirl:1.2}),startled:S(w(w({},oe),ne),{ramp:[.96,.98,1,.8,.93,1,.7,.9,.98,.8,.95,.86,.95,.97,.7,1,.95,.56],body:Z([.96,.96,.7],[.76,.92,.96],[.86,.9,1]),eyeWide:1.08,eyeTall:1.24,eyeTilt:-25,eyeSize:1.5,headWide:.93,headTall:1.15,shoulders:.9,sag:-.05,lift:.03,nod:-.06,lean:-.03,sprout:1,sproutSpread:.2,sproutTall:.07,sproutFat:.024,sproutBeat:26,pop:1.6,sproutJolt:1,fur:1.7,furPace:2.6,furRag:2.6,furFine:.8,furOften:1,furLength:.3,furUp:1,flowX:0,flowY:3,swirl:.2}),angry:S(w(w({},oe),ne),{ramp:[1,.8,.26,1,.5,.15,.98,.28,.12,.9,.14,.14,.79,.08,.2,.62,.05,.22],body:Z([.8,.1,.16],[.93,.24,.12],[.6,.06,.24]),eyeWide:1.15,eyeTall:1.05,eyeTilt:-25,eyeSize:1.3,lidTop:.42,lidTopLean:.42,lidBottom:2,headWide:1.14,headTall:.94,chin:.55,shoulders:1.06,sag:-.045,lift:-.02,nod:.1,lean:.05,tremble:.5,pop:-1,sprout:1,sproutSpread:.8,sproutTall:.03,sproutFat:.009,sproutCount:13,sproutBud:0,sproutBeat:9,sproutUp:1,fur:1.8,furPace:2.2,furRag:1.6,furFine:1.5,furOften:1,furLength:.5,furUp:1,flowX:0,flowY:2.4,swirl:.15,hueTake:.38}),deflated:S(w(w({},oe),ne),{ramp:[.5,.56,.7,.46,.52,.68,.42,.5,.66,.42,.52,.62,.46,.56,.6,.52,.6,.6],body:Z([.5,.58,.6],[.44,.5,.64],[.4,.44,.6]),eyeWide:1.1,eyeTall:.8,eyeTilt:5,eyeSize:.95,lidTop:.3,lidTopLean:-.4,gazeY:-.9,headWide:.97,headTall:.94,chin:.5,shoulders:.88,sag:.06,lift:-.045,nod:.2,roll:.1,lean:-.04,sproutCount:3,sprout:1,sproutAt:3.1416,sproutSpread:.34,sproutTall:.008,sproutFat:.012,sproutBud:.016,sproutBeat:1.3,pop:-.8,fur:.25,furPace:.3,furRag:.5,furFine:1.3,furOften:.1,furLength:.8,furUp:-1,flowX:0,flowY:-.5,swirl:0}),docile:S(w(w({},oe),ne),{ramp:[.3,.68,.52,.36,.74,.54,.45,.8,.56,.56,.86,.6,.68,.9,.66,.8,.95,.74],body:Z([.72,.92,.68],[.44,.78,.58],[.34,.66,.56]),eyeTall:.84,eyeSize:.85,gazeY:.45,headWide:.99,headTall:.98,chin:.2,shoulders:.95,sag:.018,lift:-.012,nod:.12,lean:-.03,pop:-.3,fur:.35,furPace:.35,furRag:.4,furFine:1.1,furOften:.4,furLength:1.1,flowX:.15,flowY:.3,swirl:.1}),disdainful:S(w(w({},oe),ne),{ramp:[.36,.22,.58,.44,.23,.6,.53,.25,.62,.62,.3,.64,.7,.4,.7,.78,.54,.8],body:Z([.72,.46,.74],[.5,.26,.62],[.36,.22,.52]),eyeWide:1.2,eyeTilt:-15,eyeSize:1.05,lidTop:.15,gazeY:-.3,headTall:1.02,chin:.1,shoulders:1.03,lift:.012,nod:-.1,lean:-.02,pop:.3,fur:.6,furPace:.35,furRag:.3,furFine:1.2,furOften:.2,furLength:.5,furUp:-1,flowX:0,flowY:-.25,swirl:.05}),neutral:S(w(w({},oe),ne),{ramp:[.72,.64,.46,.76,.68,.5,.8,.73,.54,.84,.78,.59,.88,.83,.65,.92,.88,.72],body:Z([.9,.85,.66],[.82,.75,.56],[.74,.66,.5]),eyeWide:1.19,eyeSize:1.05,fur:.5,furPace:.7,furRag:.8,furOften:.6,furLength:.6,flowX:.4,flowY:.4,swirl:.15,hueTake:1.4})};function Ge(e){return S(w({},e),{ramp:[...e.ramp],body:[...e.body]})}function Ue(e,t){for(let o of Object.keys(e)){let n=e[o];if(typeof n=="number")t[o]=n;else{let a=t[o];for(let r=0;r<n.length;r++)a[r]=n[r]}}return t}var fr=["headWide","headTall","shoulders","chin","sag","lift","nod","roll","lean","eyeWide","eyeTall","eyeTilt","eyeSize","uneven","lidTop","lidTopLean","lidBottom","lidBottomLean"],st=new WeakMap,pr=["ramp","body"],yn=new Set(["eyeWide","eyeTall","eyeTilt","eyeSize","uneven","lidTop","lidTopLean","lidBottom","lidBottomLean","gazeX","gazeY"]),Ct=new WeakMap,U={settle:4.74,eyes:1.5,shapes:1.15,colours:.8,shapeDamping:.7,over:.7,least:.2,most:2};function gn(e,t,o,n,a,r,l){let u=r/l;for(let s=0;s<l;s++)t=(t+n*n*(o-e)*u)/(1+2*a*n*u),e+=t*u;return[e,t]}function Wt(e,t,o,n){var u;if(o<=0)return;let a=U.settle/Math.max(.05,n),r=st.get(e);r||st.set(e,r={});let l=Math.max(1,Math.ceil(o*240));for(let s of Object.keys(t)){let h=t[s],i=e[s];if(typeof h!="number"||i===void 0||i===h&&!r[s])continue;let c=fr.includes(s)&&!yn.has(s),b=a*(yn.has(s)?U.eyes:c?U.shapes:1),[p,d]=gn(i,(u=r[s])!=null?u:0,h,b,c?U.shapeDamping:1,o,l);e[s]=p,r[s]=d}}function wn(e,t,o,n){var u;if(o<=0)return;Wt(e,t,o,n);let a=U.settle/Math.max(.05,n),r=Math.max(1,Math.ceil(o*240)),l=Ct.get(e);l||Ct.set(e,l={ramp:[],body:[]});for(let s of pr){let h=e[s],i=t[s];for(let c=0;c<i.length;c++){let[b,p]=gn(h[c],(u=l[s][c])!=null?u:0,i[c],a*U.colours,1,o,r);h[c]=b,l[s][c]=p}}}function xn(e,t){Ue(t,e),st.delete(e),Ct.delete(e)}function vn(e,t){Object.assign(e,t),st.delete(e)}function qt(e,t,o,n,a=0){for(let r=0;r<e.length;r+=3){let l=r/3,u=a+o*(Math.sin(t*.47+l*1.3)+.6*Math.sin(t*.83+l*2.9)),[s,h,i]=Ht([e[r],e[r+1],e[r+2]],u);n[r]=s,n[r+1]=h,n[r+2]=i}return n}var se=["up-nod","hard-nod","soft-nod","small-beat","eye-lead","body-lift","reverse","gap","hold","take","shake","tilt","look-away","glance","lean-in"],ut=["soft-nod","tilt","shake","glance"];function ht(e,t){return e==="speaking"||e==="listening"&&t!==void 0&&ut.includes(t)}var _e=["nod","lift","roll","turn","gazeX","gazeY","wide","squint","sag","lean","sway","pause","push"],An=new Set(["roll","turn","gazeX","sway"]),mr={nod:"head",lift:"head",roll:"head",turn:"head",gazeX:"eyes",gazeY:"eyes",wide:"eyes",squint:"eyes",sag:"body",lean:"body",sway:"body",pause:null,push:null},be={nod:.065,lift:.01,roll:.05,turn:.3,gazeX:1,gazeY:1,wide:1,squint:1,sag:.014,lean:.012,sway:.012,pause:1,push:1},A={fps:24,hz:4.5,settle:2.2,fastest:20,sizeHigh:.8,sizeSad:.4,fasterHigh:1,slowerLow:.4,sizeSpread:.12,lengthSpread:.1,wideSize:.2,wideTall:.08,wideLids:.5,squint:.5,squintTall:.12,squintSize:.06,squintAhead:.06,squintHold:2,squintHz:5,squintDamping:1.25,squintBack:3,blinkAfter:6,flowPush:3,pushHz:7,pushBack:1.8,pushFrames:3,gazeMost:[1.2,2],wideMost:[1,1.6],squintMost:[1,1.5],turnMost:[.6,1],rest:1e-4,step:1/240},N={hz:2,damping:.5,nod:.5,lift:.5,sag:.25,roll:.5,turn:.5,sway:.5,colour:.12,swirl:.6,colourMost:[.25,.5],fur:.2,furMost:[.5,1],furLeast:[.25,.5],front:.08,frontMost:[.2,.35],rest:1e-4},C={hz:6,headHz:2.2,headDamping:.6,phraseHz:.9,breath:.5,fur:.14,push:.7,nod:.012,drop:.0015,rise:.004,shoulders:.004,lean:.006,roll:.02,babble:{syllables:4.6,phrases:[2.3,1.4,3.1],breaths:[.6,.55,.8]}},Te=2.6,Q=A.settle,Xe={"up-nod":{evokes:"Lift, openness, a bright or asking tone.",why:"Richard Williams's up accent. Graf 2002 found a small dip then a rise at the start of most sentences (one speaker). The asking tone is an inference.",when:"The first stress of a sentence. Questions.",lag:{eyes:0,head:2,body:4},stroke:{at:4,way:-1},beat:8.5,weight:2,rest:1,moves:{gazeY:[{at:0,to:.5},{at:11,to:0}],nod:[{at:0,to:.35,hz:3},{at:4,to:-1},{at:8.5,to:0,hz:Te}],lift:[{at:0,to:-.3,hz:3},{at:4,to:1},{at:8.5,to:0,hz:Te}],roll:[{at:4,to:.35},{at:8.5,to:0,hz:Te}],sag:[{at:4,to:-.4},{at:8.5,to:0,hz:Q}]}},"hard-nod":{evokes:"Force and certainty.",why:"Williams's hard accent. Kelly: the biggest move of a line lands on its operative word.",when:"Once a line at most, on the word that matters most. High-arousal lines.",lag:{eyes:0,head:2,body:3},stroke:{at:4,way:1},beat:8,weight:1.5,rest:1,blink:.5,moves:{gazeY:[{at:0,to:-.5},{at:10,to:0}],nod:[{at:0,to:-.15,hz:3},{at:4,to:1,hz:3.4,damping:.5},{at:9,to:0,hz:3}],lift:[{at:0,to:.15,hz:3},{at:4,to:-.8,hz:3.4,damping:.5},{at:9,to:0,hz:3}],sag:[{at:4,to:.5},{at:9,to:0,hz:Q}]}},"soft-nod":{evokes:"Gentleness, agreement, thought.",why:"Williams's soft accent. Thomas and Johnston: the same head move played slowly reads as thoughtful.",when:"Mid-phrase, where the line keeps flowing. Calm, warm and deflated lines.",lag:{eyes:0,head:3,body:5},stroke:{at:4,way:1},beat:9.15,turns:!0,weight:2,rest:1,moves:{gazeY:[{at:0,to:-.3,hz:3},{at:12,to:0,hz:1.5}],nod:[{at:0,to:-.1,hz:2.5},{at:4,to:.7,hz:3.2},{at:9.1,to:0,hz:2.5}],lift:[{at:0,to:.1,hz:2.5},{at:4,to:-.5,hz:3.2},{at:9.1,to:0,hz:2.5}],roll:[{at:4,to:.4,hz:3.2},{at:9.1,to:0,hz:2.5}],turn:[{at:4,to:.25,hz:3.2},{at:9.1,to:0,hz:2.5}],sag:[{at:4,to:.3,hz:2},{at:9.1,to:0,hz:1.6}]}},"small-beat":{evokes:"Rhythm, keeping time, no emphasis.",why:"Kelly: lesser stresses get a small head move. Graf 2002: about 40% of accents carry a clear nod.",when:"The other stressed words in a line.",lag:{eyes:0,head:1.5,body:3},stroke:{at:0,way:1},beat:3,weight:3,rest:1,moves:{nod:[{at:0,to:.4,hz:5},{at:3,to:0,hz:3.6}],lift:[{at:0,to:-.3,hz:5},{at:3,to:0,hz:3.6}],turn:[{at:0,to:.3,hz:5},{at:3,to:0,hz:3.6}]}},"eye-lead":{evokes:"Thought. It decided before it moved.",why:"Lasseter 1994: lead with the eyes. The Disney gaze robot.",when:"The start of a line or a change of thought.",lag:{eyes:0,head:3,body:5},stroke:{at:0,way:1},beat:4.5,weight:1.5,rest:1,moves:{gazeY:[{at:0,to:-1},{at:9,to:0,hz:3}],gazeX:[{at:0,to:.5},{at:9,to:0,hz:3}],turn:[{at:0,to:.45},{at:4.5,to:0,hz:Te}],nod:[{at:0,to:.7},{at:4.5,to:0,hz:Te}],lift:[{at:0,to:-.5},{at:4.5,to:0,hz:Te}],sag:[{at:0,to:.3},{at:4.5,to:0,hz:Q}]}},"body-lift":{evokes:"A breath in, energy gathering.",why:"Johnston note 7: the body lifts four frames before the word. Takayama 2011: showing forethought raised readability and appeal.",when:"Just before the main word of an excited line.",lag:{body:0,eyes:2,head:4},stroke:{at:0,way:-1},beat:5,weight:1.5,rest:1,moves:{sag:[{at:0,to:-1},{at:9,to:0,hz:Q}],lean:[{at:0,to:1},{at:9,to:0,hz:Q}],gazeY:[{at:0,to:.4},{at:7,to:0}],nod:[{at:0,to:-.6},{at:5,to:0,hz:Q}],lift:[{at:0,to:.8},{at:5,to:0,hz:Q}]}},reverse:{evokes:"A change of mind or attitude.",why:"Larson and Kelly: the strongest tool for a big emotional turn.",when:"The turn in a line. Once in a passage.",lag:{body:0,eyes:1,head:3},stroke:{at:5,way:0},beat:8.5,weight:.7,rest:3,blink:.4,moves:{sway:[{at:0,to:-.5},{at:5,to:1},{at:24,to:0,hz:1}],gazeX:[{at:0,to:-.3},{at:5,to:.6},{at:14,to:0,hz:2}],roll:[{at:0,to:-.5},{at:5,to:1},{at:24,to:0,hz:1}],turn:[{at:0,to:-.4},{at:5,to:.8},{at:24,to:0,hz:1}]}},gap:{evokes:"Suspense, weight on the next word.",why:"Kelly: a pause just before the climax.",when:"Right before the single most important word.",lag:{eyes:5,head:7,body:9},stroke:{at:0,way:-1},beat:4,weight:1,rest:2,moves:{pause:[{at:0,to:1,hz:8},{at:6,to:0,hz:5}],gazeY:[{at:0,to:.3},{at:5,to:0}],nod:[{at:0,to:-.35},{at:4,to:0,hz:Q}],lift:[{at:0,to:.4},{at:4,to:0,hz:Q}],sag:[{at:0,to:-.25},{at:4,to:0,hz:Q}]}},hold:{evokes:"Sincerity. It lets the line land.",why:"Kelly on pause. Lasseter 1994: a full stop looks dead, so one part keeps drifting.",when:"After the line that matters most.",lag:{eyes:0,head:0,body:0},stroke:null,beat:null,weight:.6,rest:3,moves:{pause:[{at:0,to:.85,hz:3},{at:20,to:0,hz:1.5}]}},take:{evokes:"Surprise.",why:"A. Williams 2020: dip, snap to a wide extreme for two frames, settle.",when:"A reaction to something unexpected. Rare.",lag:{eyes:0,head:2,body:4},stroke:{at:4,way:-1},beat:8,weight:.4,rest:3,blink:.6,moves:{gazeY:[{at:0,to:-.5},{at:5,to:.4},{at:10,to:0}],wide:[{at:7,to:1,hz:8},{at:11,to:0,hz:2.5}],nod:[{at:0,to:.8},{at:4,to:-1,hz:8},{at:8,to:0,hz:2}],lift:[{at:0,to:-.7},{at:4,to:1.2,hz:8},{at:8,to:0,hz:2}],sag:[{at:0,to:.6},{at:3,to:-.8,hz:8},{at:7,to:0,hz:Q}]}},shake:{evokes:"No. Also very, or not sure.",why:"McClave 2000: speakers' head movements carry meaning, with patterns for intensification and for uncertain statements (abstract read). Kendon 2002 on the head shake, not read.",when:"On the word that refuses or denies. On an intensifier.",lag:{eyes:0,head:0,body:2},stroke:{at:0,way:0},beat:2.5,weight:.8,rest:2,moves:{turn:[{at:0,to:.7,hz:6},{at:2.5,to:-.7,hz:6},{at:5.5,to:.4,hz:6},{at:8.5,to:0,hz:3}],gazeX:[{at:0,to:-.25,hz:6},{at:2.5,to:.25,hz:6},{at:5.5,to:-.15,hz:6},{at:8.5,to:0,hz:3}],sway:[{at:0,to:-.2,hz:4},{at:2.5,to:.2,hz:4},{at:8.5,to:0,hz:Q}]}},tilt:{evokes:"A question, doubt, or fondness.",why:"Head tilts are reported to convey interest, uncertainty and questioning (a 2025 review of conversational head gestures, arXiv 2512.03636, snippet read). McClave 2000 links head movement to uncertain statements.",when:"A question. A line it is not sure of. A fond line.",lag:{eyes:0,head:1,body:3},stroke:{at:0,way:0},beat:6,weight:1,rest:2,moves:{roll:[{at:0,to:1,hz:3},{at:14,to:0,hz:1.6}],lift:[{at:0,to:.3,hz:3},{at:14,to:0,hz:1.6}],gazeY:[{at:0,to:.2},{at:12,to:0}],sway:[{at:0,to:-.35,hz:2.5},{at:14,to:0,hz:1.4}]}},"look-away":{evokes:"Thinking. Searching for the word.",why:"Andrist 2013: speakers look away while they think, for about 3.5 seconds, starting before they speak. Lasseter 1994: the eyes lead the head.",when:"Just before an answer. Mid-line, at a word it has to find.",lag:{eyes:0,head:3,body:6},stroke:{at:0,way:0},beat:6,weight:.8,rest:3,moves:{gazeX:[{at:0,to:1},{at:16,to:0,hz:3}],gazeY:[{at:0,to:.6},{at:16,to:0,hz:3}],turn:[{at:0,to:.8,hz:2.6},{at:16,to:0,hz:2.2}],nod:[{at:0,to:-.3,hz:2.6},{at:16,to:0,hz:2.2}],roll:[{at:0,to:.3,hz:2.6},{at:16,to:0,hz:2}]}},glance:{evokes:"This one. That one. A place for each thing it names.",why:"McClave, Kim, Tamer and Mileff 2007: the head takes a new position for each item of a list, in four languages (abstract read). McClave 2000: the head points to what is talked about.",when:"Each item of a list. Each of two alternatives. A thing on the screen.",lag:{eyes:0,head:2,body:4},stroke:{at:0,way:0},beat:4.5,weight:1,rest:0,moves:{gazeX:[{at:0,to:.8},{at:9,to:0,hz:3}],turn:[{at:0,to:.7},{at:10,to:0,hz:2.4}],nod:[{at:0,to:.25},{at:4.5,to:0,hz:Te}],sway:[{at:0,to:.4,hz:3},{at:10,to:0,hz:1.8}]}},"lean-in":{evokes:"Interest, closeness, this matters.",why:"Mehrabian's work on immediacy lists a forward lean as a cue of liking and interest (not read). Larson: the body commits before the word.",when:"The word that matters in a warm or earnest line.",lag:{head:0,eyes:1,body:2},stroke:{at:0,way:1},beat:6,weight:.8,rest:2,moves:{wide:[{at:0,to:.25,hz:4},{at:15,to:0,hz:1.6}],lean:[{at:0,to:1,hz:4},{at:16,to:0,hz:1.5}],sag:[{at:0,to:-.3,hz:4},{at:16,to:0,hz:1.5}],nod:[{at:0,to:.35,hz:4},{at:16,to:0,hz:1.6}],lift:[{at:0,to:-.2,hz:4},{at:16,to:0,hz:1.6}]}}},it=()=>({value:0,speed:0});function kn(){let e={};for(let o of _e)e[o]={value:0,speed:0,to:0,hz:A.settle,damping:1,due:[]};let t={};for(let o of se)t[o]=0;return{since:0,springs:e,way:{},side:-1,waits:t,trail:{x:0,y:0,vx:0,vy:0},swell:{value:0,speed:0},ripple:null,blink:null,voice:{level:0,amount:0,clock:0,quiet:C.breath,side:-1,quick:it(),head:it(),phrase:it(),tilt:it()}}}function Sn(e,t=Math.random,o=se){let n=o.filter(r=>e.waits[r]===0),a=t()*n.reduce((r,l)=>r+Xe[l].weight,0);for(let r of n)if(a-=Xe[r].weight,a<0)return r;return n[n.length-1]}function ct({pleasure:e,arousal:t}){let o=l=>Math.min(1,Math.max(-1,l)),n=Math.max(0,o(t)),a=Math.max(0,-o(t)),r=a*Math.max(0,-o(e));return{size:1+A.sizeHigh*n+A.sizeSad*r,speed:(1+A.fasterHigh*n)/(1+A.slowerLow*a)}}var Tn=(e,t=1)=>ct(e).speed*Math.min(4,Math.max(.25,t));function En(e,t,o=1){let n=Xe[e];return n.stroke?n.stroke.at/Tn(t,o)/A.fps:0}function br(e,t,o=1){return Xe[e].lag.head/A.fps+En(e,t,o)}function $t(e,t,o,n=Math.random,a=1,r=0,l={}){var m,f,M,x,T,F,P,H,B;let u=Math.max(0,(m=l.size)!=null?m:1);if(!(a>0)||!(u>0))return!1;let s=Xe[t],h=k=>n?1+k*(2*n()-1):1,c=ct(o).size*u*h(A.sizeSpread),b=h(A.lengthSpread)/Tn(o,l.speed),p=r==="preparation"?((M=(f=s.stroke)==null?void 0:f.at)!=null?M:0)*b/A.fps:r,d=1;Object.keys(s.moves).some(k=>An.has(k))&&(d=e.side=(x=l.side)!=null?x:-e.side);let y=1;s.turns&&(y=-((T=e.way[t])!=null?T:-1),e.way[t]=y),e.since=0;let g=(k,W)=>k/A.fps+Math.max(0,W*b/A.fps-p),v=s.beat===null?null:g(s.lag.head,s.beat);e.ripple=v===null||!s.stroke?null:{from:g(s.lag.head,s.stroke.at),at:v,up:-s.stroke.way*y,across:s.stroke.way===0?d:0,speed:1/b},e.blink=v!==null&&s.blink&&n&&n()<s.blink?v+A.blinkAfter*b/A.fps:null;for(let k of _e){let W=e.springs[k];if(k==="squint"){let q=s.stroke,ae=q?Math.abs((H=(P=(F=s.moves.nod)==null?void 0:F.find(le=>le.at===q.at))==null?void 0:P.to)!=null?H:0):0;if(!q||v===null||q.way===0||s.moves.wide||ae===0){W.due=[{time:0,to:0,hz:A.settle,damping:1}];continue}W.due=[{time:Math.max(0,g(s.lag.head,q.at)-A.squintAhead),to:-q.way*y*ae*A.squint*c*Math.sqrt(a),hz:A.squintHz/b,damping:A.squintDamping},{time:g(s.lag.head,((B=s.beat)!=null?B:0)+A.squintHold),to:0,hz:A.squintBack/b,damping:1}];continue}if(k==="push"){let q=v;W.due=q===null?[{time:0,to:0,hz:A.pushBack,damping:1}]:[{time:q,to:c,hz:A.pushHz,damping:1},{time:q+A.pushFrames*b/A.fps,to:0,hz:A.pushBack,damping:1}];continue}let ee=s.moves[k];if(!ee){W.due=[{time:0,to:0,hz:A.settle,damping:1}];continue}let xe=mr[k],E=xe?s.lag[xe]:0,L=xe==="eyes"?Math.sqrt(a):a,ve=be[k]*(k==="pause"?1:c*(An.has(k)?d:y)*L),Ae=ee.filter((q,ae)=>ae===ee.length-1||ee[ae+1].at*b/A.fps>p);W.due=Ae.map(q=>{var ae,le;return{time:g(E,q.at),to:q.to*ve,hz:Math.min(A.fastest,((ae=q.hz)!=null?ae:A.hz)/b),damping:(le=q.damping)!=null?le:1}})}for(let k of se)e.waits[k]=Math.max(0,e.waits[k]-1);return e.waits[t]=s.rest,!0}function Fn(e,t,o,n,a,r={},l=Math.random){if(!a||!(a>0))return void $t(e,o,n,l,1,"preparation",r);let u=br(o,n,r.speed);if(a>=u)return void t.push({name:o,options:r,wait:a-u});$t(e,o,n,l,1,Math.min(En(o,n,r.speed),u-a),r)}function zn(e,t,o,n,a=Math.random){for(let r=0;r<t.length;r++){let l=t[r];l.wait-=n,!(l.wait>0)&&(t.splice(r--,1),$t(e,l.name,o,a,1,-l.wait,l.options))}}function Pn(e){let t=e.ripple;return t?{wait:t.at-e.since,begun:e.since>=t.from,up:t.up,across:t.across,speed:t.speed}:null}function Rn(e){e.ripple=null}function Ln(e){return e.blink===null||e.since<e.blink?!1:(e.blink=null,!0)}function Nn(e,t,o){e.voice.level=t===null?null:Math.min(1,Math.max(0,t)),e.voice.amount=Math.max(0,o)}function yr(e){let{syllables:t,phrases:o,breaths:n}=C.babble,a=e%(o.reduce((u,s)=>u+s,0)+n.reduce((u,s)=>u+s,0)),r=0;for(;a>=o[r]+n[r];)a-=o[r]+n[r++];if(a>=o[r])return 0;let l=.5-.5*Math.cos(2*Math.PI*t*a);return(.75+.25*Math.sin(1.7*e))*(.4+.6*l)}function lt(e,t,o,n,a){let r=2*Math.PI*o;e.speed=(e.speed+r*r*(t-e.value)*a)/(1+2*n*r*a),e.value+=e.speed*a}function Bn(e){let{head:t,phrase:o,tilt:n}=e.voice;return{nod:C.nod*t.value,lift:C.rise*o.value-C.drop*t.value,roll:C.roll*n.value}}function dt(e){e.ripple=null,e.blink=null,e.voice.level=0;for(let t of _e){let o=e.springs[t];!o.due.length&&o.to===0||(o.due=[],o.to=0,o.hz=A.settle,o.damping=1)}}function _n(e){dt(e);for(let o of _e)e.springs[o].value=e.springs[o].speed=0;e.trail.x=e.trail.y=e.trail.vx=e.trail.vy=0,e.swell.value=e.swell.speed=0;let t=e.voice;for(let o of[t.quick,t.head,t.phrase,t.tilt])o.value=o.speed=0;t.quiet=C.breath}function Mn(e){let t=e.springs,o=Bn(e);return{down:N.nod*(t.nod.value+o.nod)/be.nod-N.lift*(t.lift.value+o.lift)/be.lift+N.sag*t.sag.value/be.sag,across:N.roll*(t.roll.value+o.roll)/be.roll+N.turn*t.turn.value/be.turn+N.sway*t.sway.value/be.sway}}function Yt(e,t){if(t<=0)return;let o=Math.ceil(t/A.step),n=t/o;for(let h=0;h<o;h++){e.since+=n;for(let m of _e){let f=e.springs[m];for(;f.due.length&&f.due[0].time<=e.since;){let x=f.due.shift();f.to=x.to,f.hz=x.hz,f.damping=x.damping}let M=2*Math.PI*f.hz;f.speed=(f.speed+M*M*(f.to-f.value)*n)/(1+2*f.damping*M*n),f.value+=f.speed*n}let i=e.voice;i.clock+=n;let c=i.level===null?yr(i.clock):i.level;c>0?(i.quiet>=C.breath&&(i.side=-i.side),i.quiet=0):i.quiet+=n;let b=i.quiet<C.breath?i.amount:0;lt(i.quick,c*i.amount,C.hz,1,n),lt(i.head,c*i.amount,C.headHz,C.headDamping,n),lt(i.phrase,b,C.phraseHz,1,n),lt(i.tilt,b*i.side,C.phraseHz,1,n);let{down:p,across:d}=Mn(e),y=e.trail,g=2*Math.PI*N.hz;y.vx=(y.vx+g*g*(d-y.x)*n)/(1+2*N.damping*g*n),y.vy=(y.vy+g*g*(p-y.y)*n)/(1+2*N.damping*g*n),y.x+=y.vx*n,y.y+=y.vy*n;let v=e.swell;v.speed=(v.speed+g*g*(Math.sqrt(p*p+d*d)-v.value)*n)/(1+2*N.damping*g*n),v.value+=v.speed*n}for(let h of _e){let i=e.springs[h],c=A.rest*be[h];!i.due.length&&i.to===0&&Math.abs(i.value)<c&&Math.abs(i.speed)<10*c&&(i.value=i.speed=0)}let a=e.voice;if(a.level===0&&a.quiet>=C.breath)for(let h of[a.quick,a.head,a.phrase,a.tilt])Math.abs(h.value)<A.rest&&Math.abs(h.speed)<10*A.rest&&(h.value=h.speed=0);let{down:r,across:l}=Mn(e),u=e.trail;r===0&&l===0&&Math.max(Math.abs(u.x),Math.abs(u.y))<N.rest&&Math.max(Math.abs(u.vx),Math.abs(u.vy))<10*N.rest&&(u.x=u.y=u.vx=u.vy=0);let s=e.swell;r===0&&l===0&&Math.abs(s.value)<N.rest&&Math.abs(s.speed)<10*N.rest&&(s.value=s.speed=0)}var On=()=>({flowX:0,flowY:0,swirl:0,fur:1,slideX:0,slideY:0});function In(e,t){let{x:o,y:n}=e.trail,a=Math.hypot(o,n),r=(h,i)=>a>0?ye(h*a,i)/a:h,l=r(N.colour,N.colourMost),u=r(N.front,N.frontMost);t.flowX=l*o,t.flowY=-l*n,t.swirl=N.swirl*t.flowY;let s=N.fur*e.swell.value;return t.fur=(1+ye(s,s<0?N.furLeast:N.furMost))*(1+C.fur*Math.max(0,e.voice.quick.value)),t.slideX=u*o,t.slideY=-u*n,t}var Gt=e=>Math.min(1,Math.max(0,e.springs.pause.value)),Dn=e=>A.flowPush*Math.max(0,e.springs.push.value)+C.push*Math.max(0,e.voice.quick.value);function Cn(e,t){let o=Math.max(1,Math.abs(t));return ye(t+ye(e.springs.turn.value,A.turnMost),[o,o+.2])}var Hn=e=>e.springs.sway.value;function ye(e,[t,o]){let n=Math.abs(e);return n<=t?e:Math.sign(e)*(t+(o-t)*Math.tanh((n-t)/(o-t)))}function Wn(e,t,o){Ue(e,o);let n=t.springs,a=ye(n.wide.value,A.wideMost),r=ye(n.squint.value,A.squintMost),l=Bn(t);return o.nod+=n.nod.value+l.nod,o.lift+=n.lift.value+l.lift,o.roll+=n.roll.value+l.roll,o.gazeX+=ye(n.gazeX.value,A.gazeMost),o.gazeY+=ye(n.gazeY.value,A.gazeMost),o.eyeSize*=(1+A.wideSize*a)*(1+A.squintSize*r),o.eyeTall*=(1+A.wideTall*a)*(1+A.squintTall*r),o.lidTop+=A.wideLids*a,o.lidBottom+=A.wideLids*a,o.sag+=n.sag.value-C.shoulders*t.voice.phrase.value,o.lean+=n.lean.value+C.lean*t.voice.phrase.value,o}var Ut=["idle","listening","thinking","speaking","working"],qn=["eyeTilt","gazeX","gazeY","nod","roll","lean","lift","sag","swirl"],$n=["eyeWide","eyeTall","eyeSize","glow","shoulders"],Yn=["fur","furPace","furRag","furFine","furLength"],gr={idle:null,listening:{hue:40,flow:.4,add:{eyeTilt:-15,nod:.07,lean:.07,lift:.01,sag:-.008},times:{eyeWide:1.08,eyeTall:1.14,eyeSize:1.2,shoulders:.98},waves:{fur:1.35,furPace:.3}},thinking:{hue:-40,flow:1.5,add:{eyeTilt:-11,gazeX:.9,gazeY:1.3,nod:-.1,roll:.1,swirl:.5},times:{eyeSize:.96,shoulders:.98},waves:{fur:.8,furPace:1.6,furLength:.6}},speaking:{hue:-20,flow:2.5,add:{nod:.02,lean:.03,lift:.006},times:{eyeTall:1.05,eyeSize:1.1,glow:1.4},waves:{fur:1.05,furPace:1.1}},working:null};function wr(e){var n,a,r,l,u;let t=gr[e],o={hue:(n=t==null?void 0:t.hue)!=null?n:0,flowPace:(a=t==null?void 0:t.flow)!=null?a:1};for(let s of qn)o[s]=(r=t==null?void 0:t.add[s])!=null?r:0;for(let s of $n)o[s]=(l=t==null?void 0:t.times[s])!=null?l:1;for(let s of Yn)o[s]=(u=t==null?void 0:t.waves[s])!=null?u:1;return o}var ft=Object.fromEntries(Ut.map(e=>[e,wr(e)]));function Gn(e,t,o){Ue(e,o);let n=typeof t=="string"?ft[t]:t;o.hue+=n.hue*o.hueTake,o.flowPace*=n.flowPace;for(let a of qn)o[a]+=n[a];for(let a of $n)o[a]*=n[a];for(let a of Yn)o[a]*=n[a];return o}var xr=1/120,pt=-1.25,vr=-1.05,Xt=.02,Un=8,Ar=.1,Ee=(e,t=0)=>{let o=.35*Math.sin(e*1.7),n=Math.sqrt(1-o*o),a={x:Math.cos(e)*n,y:Math.sin(e)*n,z:o},r=Math.abs(t),l=a.x*(1-r)+.18*Math.sin(e)*r,u=a.y*(1-r)+Math.sign(t)*r,s=a.z*(1-r)+.1*r,h=Math.hypot(l,u,s)||1;return{x:l/h,y:u/h,z:s/h}};function jn(){return{amount:0,speed:0,spin:0,spinSpeed:0,spun:!1,turned:0,wobble:0,wobbleSpeed:0,waves:[S(w({},Ee(.4)),{front:pt}),S(w({},Ee(.4)),{front:99})],heading:.4,lead:pt}}function Mr(e,t,o,n,a,r){let l=2*Math.PI*n,u=t+(l*l*(o-e)-2*a*l*t)*r;return[e+u*r,u]}var kr=(e,t,o)=>{let n=Math.min(Math.max((o-e)/(t-e),0),1);return n*n*(3-2*n)},jt=(e,t)=>e*(.11+1.2*t);function Xn(e,t,o,n){let a=jt(o,n)+Xt;return e.front<=-1-a||e.front>=1+1.1*t+a}function Vn(e,t,o,n){return Xn(e.waves[1],t,o,n)?1:Xn(e.waves[0],t,o,n)?0:-1}function Kn(e,t,o,n,a,r,l=1,u=z.spikeGap){var i;for(let c of e.waves)c.front+=r*t*((i=c.fast)!=null?i:1);e.lead+=r*t;let s=Math.max(z.waveGap,.55*o+.02)+(1-a)*1.8,h=()=>(e.heading+=2.4,e.lead=pt,e.amount>=1&&(e.wobbleSpeed-=z.waveKnock),S(w({},Ee(e.heading,n)),{front:pt}));if(e.waves[0].fast===void 0&&e.waves[1].fast===void 0)e.waves[0].front>=s&&(e.waves=[h(),e.waves[0]]);else if(e.lead>=s){let c=Vn(e,o,l,u);c>=0&&(e.waves=[h(),e.waves[1-c]])}}function Jn(e,t,o,n,a,r){var h;let l=Vn(e,o,n,a);if(l>=0){if(t.wait>0)return!1;let i=t.across!==0?Ee(t.across>0?0:Math.PI):Ee(e.heading,t.up);return e.waves=[S(w({},i),{front:Math.min(vr,-1-jt(n,a)-Xt),fast:t.fast}),e.waves[1-l]],!0}if(!t.begun)return!1;let u=e.waves[0].front>=e.waves[1].front?e.waves[0]:e.waves[1],s=1+1.1*o+jt(n,a)+Xt-u.front;return s>Un*(t.wait+Ar)||(u.front+=Math.min(t.wait>0?s*Math.min(1,r/t.wait):s,Un*r),u.fast=(h=u.fast)!=null?h:1),!1}function Zn(e,t,o,n,a,r,l,u,s,h,i,c=.5,b=1,p=z.spikeGap){let d=t?1:0;if(o!==null)e.amount=o,e.spin=o,e.wobble=0;else if(n)e.amount=d,e.spin=0,e.wobble=0,e.spun=t;else{!t&&e.spun&&(e.spun=!1,e.spin=Math.min(1,Math.max(0,c)),e.spinSpeed=0);let y=Math.max(1,Math.ceil(i/xr));for(let g=0;g<y;g++){let v=Math.max(-z.pace,Math.min(z.pace,(d-e.amount)*z.landing));e.speed+=(v-e.speed)*Math.min(1,i/y*z.ease),e.amount+=e.speed*(i/y);let m=Math.max(-z.spinPace,Math.min(z.spinPace,((e.spun?0:d)-e.spin)*z.spinLanding));e.spinSpeed+=(m-e.spinSpeed)*Math.min(1,i/y*z.ease),e.spin+=e.spinSpeed*(i/y),!t&&e.spin<0&&(e.spin=0,e.spinSpeed=0),[e.wobble,e.wobbleSpeed]=Mr(e.wobble,e.wobbleSpeed,z.wobblePush*e.speed-z.stirPush*Math.min(r,4),z.wobbleHz,z.wobbleDamping,i/y)}Math.abs(e.amount-d)<.0015&&Math.abs(e.speed)<.01&&(e.amount=d,e.speed=0),t&&!e.spun&&e.spin>.9985&&(e.spun=!0,e.spin=0,e.spinSpeed=0)}e.amount=Math.min(Math.max(e.amount,0),1),e.turned=e.spin*kr(.45,.9,e.amount),n?(e.waves=[S(w({},Ee(.4)),{front:.15}),S(w({},Ee(.4)),{front:99})],e.lead=.15):Kn(e,l*(1+.6*a),u,s,h,i,b,p)}function Qn(e,t,o,n,a){let r=a*t.flowPace*o*(1+Dn(n));e.x+=r*t.flowX,e.y+=r*t.flowY,e.swirl+=r*(.4+t.swirl)}function ea(e,t,o){return o.x=e.x+t.flowX,o.y=e.y+t.flowY,o.swirl=e.swirl+t.swirl,o}function Kt(e,t){return e.front+t.slideX*e.x+t.slideY*e.y}var Vt={pace:4,slowest:.2,late:.12};function ta(e,t,o){return{length:e.furLength*t/.6,rag:e.furRag,gap:z.spikeGap*o*e.furFine}}function oa(e,t,o,n,a){let r=Pn(e);if(!r)return;let l=Vt.pace*Math.sqrt(r.speed)/Math.max(o.furPace,Vt.slowest);(Jn(t,S(w({},r),{fast:l}),n.length,n.rag,n.gap,a)||r.wait<-Vt.late)&&Rn(e)}function Jt(e,t,o){let n=Math.max(0,Math.min(1,(o-e)/(t-e)));return n*n*(3-2*n)}function na(e,t,{amount:o,radius:n,feel:a,spikiness:r}){let l=Math.max(t.wide,t.half),u=Jt(.48,.9,o),s=l/.73,h=s+(n/.66-s)*u,i=a.sproutTall*Math.sqrt(t.wide*t.half)/rt,c=t.half*a.headTall+2*i+(.2+.12*a.sproutUp)*l,b=Jt(.2,.8,a.sprout)*Math.min(1,r/nt)*(1-Jt(0,.3,o)),p=Math.max(0,c-s)*b;return{unit:Math.min(e.width,e.height)/(2*(h+.6*p)),lift:-.4*p}}var Oe=ke.length,Ie=Se.length,aa=`
uniform vec3 uRamp[${Oe}];
uniform float uSlide;    // how far the head's bands are pushed by the flow, as a share of the ramp
uniform vec3 uFlowed;    // how far the colours have travelled across, up, and round
uniform vec3 uFlow;      // which way they travel, as a direction, and how hard they swirl
uniform vec4 uPatch[${Ie}];      // x, y, radius, unused
uniform vec3 uPatchColor[${Ie}];

// A point along the head's ramp, 0 at the crown and 1 at the chin.
vec3 rampAt(float along) {
  float t = clamp(along, 0.0, 1.0) * float(${Oe-1});
  vec3 color = uRamp[0];
  for (int i = 1; i < ${Oe}; i++) {
    color = mix(color, uRamp[i], clamp(t - float(i) + 1.0, 0.0, 1.0));
  }
  return color;
}

// Where on the ramp a point of the head sits. local.y runs from -1 at the chin
// to 1 at the crown. rim is 0 facing the viewer and 1 at the outline.
float rampPlace(vec3 local, float rim) {
  // The outline reads a little further up the ramp, so the bands curve with the head.
  // The colours never sit still. They are twisted round the middle of the head
  // by the feeling's swirl, and ripples of colour travel the way it flows.
  float twist = uFlow.z * 0.9 * sin(uFlowed.z * 1.7 - 2.4 * length(local.xy));
  float c = cos(twist), s = sin(twist);
  vec2 at = vec2(c * local.x - s * local.y, s * local.x + c * local.y);
  float slide = uSlide * (uFlow.x * sin(3.2 * at.x - 3.0 * uFlowed.x + 1.3 * at.y)
    + uFlow.y * sin(3.2 * at.y - 3.0 * uFlowed.y + 1.1 * at.x)
    + 0.35 * sin(uFlowed.z * 1.3 + 2.0 * at.x));
  return (1.0 - at.y) * 0.5 - 0.1 * rim * rim + slide;
}

vec3 headColour(vec3 local, float rim) {
  vec3 color = rampAt(rampPlace(local, rim));
  // The chin's colour runs up the jaw line.
  float jaw = 0.8 * rim * rim * rim * smoothstep(0.1, -0.8, local.y);
  return mix(color, uRamp[${Oe-1}], jaw);
}

// p is in figure units, with the head's centre at the origin.
vec3 bodyColour(vec2 p) {
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < ${Ie}; i++) {
    vec2 d = p - uPatch[i].xy;
    float w = exp(-dot(d, d) / (uPatch[i].z * uPatch[i].z));
    sum += uPatchColor[i] * w;
    total += w;
  }
  return sum / max(total, 1e-5);
}
`;var ra=e=>e.toFixed(5),sa=72,ia=`
uniform float uBall;     // 0 the figure, 1 the ball
uniform float uSpin;     // how far the forming ball has turned, in radians
uniform float uBallR;    // the ball's radius, in units
uniform float uWobble;   // the ball's jiggle. Above 0 it stands taller, below 0 it sits wider
uniform vec4 uWaveA;     // the way a wave runs across the ball, and where its front is along that way
uniform vec4 uWaveB;     // the wave before it, still leaving
uniform float uRag;      // how ragged a wave's front is. 1 is the plain ball's
uniform vec3 uSpike;     // angle between spikes in radians, the tallest spike in units, the wave's length in radii

const vec2 BALL_AT = vec2(${ra(z.centre.x)}, ${ra(z.centre.y)});
const float SPIKE_FILL = 0.92;   // how much of its place in the lattice a spike's foot fills

float hash2(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}

// Set once a pixel in main(): how far the head has become the ball, the ball's
// turn, how far the spikes have come out, and where the eyes are on the ball.
float gShape;
mat3 gSpin;
float gGrow;
vec2 gEyeLeft;
vec2 gEyeRight;
float gEyeClear;

// A turn about an axis leaning a little off upright, so the ball's colours wobble as it spins.
mat3 spinMatrix(float angle) {
  const vec3 a = vec3(0.2873, 0.9578, 0.0);
  float c = cos(angle), s = sin(angle), k = 1.0 - c;
  return mat3(
    c + a.x * a.x * k, a.y * a.x * k + a.z * s, a.z * a.x * k - a.y * s,
    a.x * a.y * k - a.z * s, c + a.y * a.y * k, a.z * a.y * k + a.x * s,
    a.x * a.z * k + a.y * s, a.y * a.z * k - a.x * s, c + a.z * a.z * k);
}

float smax(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (a - b) / k, 0.0, 1.0);
  return mix(b, a, h) + k * h * (1.0 - h);
}

float smin(float a, float b, float k) {
  return -smax(-a, -b, k);
}

// How unsettled the ball is. Most while it is half formed, none at either end.
float doughy() {
  return 4.0 * uBall * (1.0 - uBall);
}

// Multiplying a point by this brings the jiggling ball back to a round one.
// Taller means narrower, so it keeps its volume.
vec3 ballStretch() {
  float tall = exp(0.3 * uWobble);
  return vec3(sqrt(tall), 1.0 / tall, sqrt(tall));
}

// The most the surface swells in or out.
float swellMost() {
  return uBallR * (0.035 + 0.13 * doughy());
}

// How far the liquid's surface swells beyond the radius, in a direction. Slow
// rolling lobes. Large while the ball forms, and never quite gone.
float ballSwell(vec3 dir) {
  float roll = sin(dot(dir, vec3(2.1, 1.3, -1.7)) + 1.5 * uClock + 6.0 * uBall)
    + 0.7 * sin(dot(dir, vec3(-1.6, 2.4, 1.1)) * 1.6 - 2.2 * uClock + 2.0);
  return swellMost() * roll / 1.7;
}

// The ball without its spikes, about its own middle.
float ballDistance(vec3 q) {
  vec3 stretch = ballStretch();
  vec3 s = q * stretch;
  float r = length(s);
  return (r - uBallR - ballSwell(s / max(r, 1e-4))) / max(stretch.x, stretch.y);
}

// The middle of the spike nearest a direction, and a number of its own from 0
// to 1. The spikes sit in rows round the ball, each row shifted half a step
// from the one below.
vec4 spikeNear(vec3 dir) {
  float gap = uSpike.x;
  float row = floor(asin(clamp(dir.y, -1.0, 1.0)) / gap + 0.5);
  float lat = clamp(row * gap, -1.5708, 1.5708);
  float count = max(floor(6.2832 * cos(lat) / gap + 0.5), 1.0);
  float pace = 6.2832 / count;
  float shift = mod(row, 2.0) * 0.5 * pace;
  float col = floor((atan(dir.z, dir.x) - shift) / pace + 0.5);
  float lon = col * pace + shift;
  return vec4(cos(lat) * cos(lon), sin(lat), cos(lat) * sin(lon), hash2(vec2(row + 61.0, mod(col, count) + 17.0)));
}

// How far one wave has lifted a spike, 0 to 1. The front is not a straight
// line: it bends, and each spike answers a little early or late. Behind the
// front the spikes stay up for the wave's length, then drop.
float waveLift(vec3 middle, float own, vec4 wave) {
  float bend = 0.07 * sin(dot(middle, vec3(3.1, -2.3, 1.7)) * 2.0 + 1.3 * wave.w)
    + 0.04 * sin(dot(middle, vec3(-2.2, 4.1, 3.3)) * 2.6);
  float behind = wave.w - dot(middle, wave.xyz) + uRag * (bend + (own - 0.5) * 2.4 * uSpike.x);
  float len = uSpike.z * mix(0.7, 1.1, fract(own * 7.31));
  float up = smoothstep(0.0, 1.5 * uSpike.x + 0.02, behind);
  float down = 1.0 - smoothstep(0.5 * len, len, behind);
  // Tallest just behind the front.
  return up * down * (0.75 + 0.25 * exp(-behind / (0.3 * len + 0.02)));
}

// How far the waves have lifted a spike on the figure, 0 to 1, with the same floor as the ball's.
float furLift(vec3 middle, float own) {
  return 0.06 + 0.94 * max(waveLift(middle, own, uWaveA), waveLift(middle, own, uWaveB));
}

// How tall a spike stands, as a share of the tallest.
float spikeLift(vec4 near) {
  float lift = max(waveLift(near.xyz, near.w, uWaveA), waveLift(near.xyz, near.w, uWaveB));
  // Never quite flat, so the whole ball keeps its grain.
  lift = 0.06 + 0.94 * lift;
  // None over the eyes.
  if (near.z > 0.0) {
    vec2 at = near.xy * uBallR;
    lift *= smoothstep(1.0, 1.7, min(length(at - gEyeLeft), length(at - gEyeRight)) / gEyeClear);
  }
  return lift;
}

// How far a point is from the nearest spike or from the ball under it. Below 0
// it is inside. across: sideways from the spike's axis. above: height over the
// ball's surface. tall: the spike's height. A spike is a cone, so it ends in a point.
float spikeGap(float across, float above, float tall) {
  if (tall <= 1e-5) return above;
  float wide = 0.5 * SPIKE_FILL * uSpike.x * uBallR;
  float side = (across / wide + above / tall - 1.0) * wide * tall / sqrt(wide * wide + tall * tall);
  return min(above, side);
}

// One look at the ball along a ray, at one distance. Returns how far that
// point is from the surface, spikes included.
float ballGapAt(vec3 s, out vec4 near, out float tall, out float above) {
  float r = length(s);
  vec3 dir = s / max(r, 1e-4);
  above = r - uBallR - ballSwell(dir);
  tall = 0.0;
  near = vec4(0.0);
  float most = uSpike.y * gGrow;
  if (most <= 0.0 || above >= most) return above;
  near = spikeNear(dir);
  float across = length(dir - near.xyz) * uBallR;
  if (across >= 0.5 * SPIKE_FILL * uSpike.x * uBallR) return above;
  tall = most * spikeLift(near);
  return spikeGap(across, above, tall);
}

// Finds where a ray meets the ball, spikes and all. The spikes are too fine
// and too steep to be found by stepping on a distance, so the ray is walked
// through the layer they stand in, three looks to a spike, and the crossing is
// then narrowed down. o and d are the ray in the ball's own frame.
// Returns x: how solid the pixel is, 0 to 1. y: how high up a spike the point
// is, as a share of the tallest. z: how far the spike it struck has risen, 0
// to 1. foot is the point on the ball's surface under it.
vec3 ballWalk(vec3 o, vec3 d, float edge, out vec3 foot) {
  foot = vec3(0.0);
  vec3 stretch = ballStretch();
  vec3 so = o * stretch;
  vec3 sd = d * stretch;
  float aa = dot(sd, sd), bb = dot(so, sd), cc = dot(so, so);
  float most = uSpike.y * gGrow;
  float outer = uBallR + swellMost() + most + edge;
  float found = bb * bb - aa * (cc - outer * outer);
  if (found <= 0.0) return vec3(0.0);
  float from = (-bb - sqrt(found)) / aa;
  float to = (-bb + sqrt(found)) / aa;
  // Once inside this, the ray is under the surface whatever the swell.
  float inner = uBallR - swellMost() - 0.002;
  float under = bb * bb - aa * (cc - inner * inner);
  if (under > 0.0) to = (-bb - sqrt(under)) / aa;

  // How far the ray passes from the middle sets how fast it crosses spikes.
  float miss = sqrt(max(cc - bb * bb / aa, 0.0));
  float pace = min(uSpike.x / 3.0 * uBallR * uBallR / (max(miss, 1e-4) * sqrt(aa)), (to - from) / 5.0);
  pace = max(pace, (to - from) / ${sa}.0);

  vec4 near;
  float tall;
  float above;
  float t = from;
  float before = from;
  float nearest = 1.0;
  float nearestAt = from;
  bool hit = false;
  float risen = 0.0;
  for (int i = 0; i <= ${sa}; i++) {
    t = min(from + pace * float(i), to);
    float gap = ballGapAt(so + sd * t, near, tall, above);
    if (gap < 0.0) { hit = true; break; }
    if (gap < nearest) { nearest = gap; nearestAt = t; }
    before = t;
    if (t >= to) break;
  }
  if (hit) {
    // Narrowed down against the spike that was struck.
    vec4 struck = near;
    float struckTall = tall;
    float outside = before;
    risen = struckTall / max(most, 1e-5);
    for (int i = 0; i < 6; i++) {
      float mid = 0.5 * (outside + t);
      vec3 s = so + sd * mid;
      float r = length(s);
      vec3 dir = s / max(r, 1e-4);
      float over = r - uBallR - ballSwell(dir);
      float gap = spikeGap(length(dir - struck.xyz) * uBallR, over, struckTall);
      if (gap < 0.0) t = mid; else outside = mid;
    }
  } else {
    // A ray that skims the ball between two looks is measured where it passes closest.
    float middle = -bb / aa;
    if (middle > from && middle < to) {
      float gap = ballGapAt(so + sd * middle, near, tall, above);
      if (gap < nearest) { nearest = gap; nearestAt = middle; }
    }
    t = nearestAt;
  }
  vec3 s = so + sd * t;
  float r = length(s);
  vec3 dir = s / max(r, 1e-4);
  float ground = uBallR + ballSwell(dir);
  foot = dir * ground / stretch;
  float high = clamp((r - ground) / max(uSpike.y, 1e-4), 0.0, 1.0);
  return vec3(hit ? 1.0 : 1.0 - smoothstep(0.0, edge, nearest), high, risen);
}
`;function la(e,t,o,n,a){let r=a*a,l=r*a;return((1-3*a+3*r-l)*e+(4-6*r+3*l)*t+(1+3*a+3*r-3*l)*o+l*n)/6}function ua(e){let t=e.length,o=[2*e[0][0]-e[1][0],e[1][1]],n=[2*e[t-1][0]-e[t-2][0],2*e[t-1][1]-e[t-2][1]],a=[o,...e,n],r=(i,c)=>la(a[i][0],a[i+1][0],a[i+2][0],a[i+3][0],c),l=(i,c)=>la(a[i][1],a[i+1][1],a[i+2][1],a[i+3][1],c),u=[];for(let i=0;i<t-1;i++)u.push(r(i,0));let s=u[0],h=r(t-2,1);return i=>{if(i<=s)return l(0,0);if(i>=h)return l(t-2,1);let c=0;for(;c<t-2&&i>u[c+1];)c++;let b=0,p=1;for(let d=0;d<32;d++){let y=(b+p)/2;r(c,y)<i?b=y:p=y}return l(c,(b+p)/2)}}function ha(e){let t=[];for(let o=0;o<512;o++){let n=-1+2*o/511,a=n<e.mid,r=Math.min(1,a?(e.mid-n)/(e.mid+1):(n-e.mid)/(1-e.mid)),l=a?e.low:e.high;t.push(e.wide*Math.pow(Math.max(0,1-Math.pow(r,l)),1/l))}return t}var Sr=1.1;function ge(e){return{name:e.name,half:e.half,widths:ha(e),full:ha(S(w({},e),{low:e.low+Sr})),wide:e.wide,depth:e.depth,drift:0,pivot:e.pivot*e.half,eyes:{x:e.eyes.fx*e.wide,y:e.eyes.fy*e.half,halfWide:e.eyes.w/2,halfTall:e.eyes.h/2,tilt:e.eyes.tilt,pill:e.eyes.pill,swing:e.eyes.swing}}}var ca={fy:.05,w:.03,h:.052,tilt:0,pill:1,swing:0},Tr={fx:.58,fy:-.15,w:.022,h:.022,tilt:0,pill:1,swing:0},Er={fx:.49,fy:.15,w:.052,h:.036,tilt:0,pill:1,swing:.5},Fr={fx:.42,fy:-.05,w:.058,h:.062,tilt:0,pill:1,swing:0},zr={fx:.5,fy:.15,w:.052,h:.1,tilt:0,pill:1,swing:0},Pr={fx:.45,fy:-.15,w:.08,h:.08,tilt:0,pill:1,swing:0},Rr={fx:.6,fy:0,w:.052,h:.06,tilt:0,pill:1,swing:0},we=1.1,ie={small:ge({name:"Small",half:.105,wide:.115,mid:-.1,low:2.1,high:2,depth:we,pivot:-.24,eyes:Tr}),capsule:ge({name:"Capsule",half:.19,wide:.105,mid:0,low:3.2,high:3.2,depth:we,pivot:-.42,eyes:zr}),big:ge({name:"Big",half:.17,wide:.16,mid:-.15,low:2.3,high:2.1,depth:we,pivot:-.41,eyes:Fr}),block:ge({name:"Block",half:.12,wide:.125,mid:.6,low:2.6,high:2.95,depth:we,pivot:-.3,eyes:Er}),pebble:ge({name:"Pebble",half:.115,wide:.16,mid:-.1,low:1.9,high:1.8,depth:we,pivot:-.26,eyes:S(w({},ca),{fx:.41})}),drop:ge({name:"Drop",half:.17,wide:.12,mid:-.35,low:2.2,high:1.55,depth:we,pivot:-.42,eyes:S(w({},ca),{fx:.4})}),dome:ge({name:"Dome",half:.13,wide:.135,mid:-.7,low:5,high:2,depth:we,pivot:-.35,eyes:Pr}),loaf:ge({name:"Loaf",half:.095,wide:.19,mid:0,low:3.2,high:3.2,depth:we,pivot:-.16,eyes:Rr})},mt=Object.keys(ie);var da=.7;function Fe(e,t,o={}){var s,h;let n=ua(t),a=[];for(let i=0;i<512;i++)a.push(n(da*(1-i/511)));let r=a[511],l=Math.max(...a),u=(s=o.neck)!=null?s:t[0][1];for(let i=0;i<512;i++){let c=a[i]+(u-r)*(1-Math.min(1,Math.max(0,(a[i]-r)/(l-r))));a[i]=u+(c-u)*((h=o.shoulders)!=null?h:1)}return{name:e,widths:a,top:0,base:-da,neck:u,widest:Math.max(...a)}}var ze={mountain:Fe("Mountain",[[0,.058],[.025,.066],[.07,.24],[.14,.335],[.3,.385],[.7,.4]],{shoulders:.9}),column:Fe("Column",[[0,.06],[.03,.13],[.08,.165],[.2,.175],[.7,.18]],{neck:.045}),square:Fe("Square",[[0,.05],[.03,.05],[.05,.085],[.085,.29],[.125,.338],[.3,.35],[.7,.35]],{neck:.047}),longneck:Fe("Long neck",[[0,.03],[.1,.032],[.16,.06],[.26,.16],[.45,.22],[.7,.25]]),slight:Fe("Slight",[[0,.04],[.04,.1],[.12,.15],[.6,.19]]),shrug:Fe("Shrug",[[0,.055],[.02,.062],[.05,.2],[.09,.238],[.16,.25],[.7,.26]]),taper:Fe("Taper",[[0,.035],[.05,.045],[.1,.11],[.2,.14],[.45,.17],[.7,.2]])},bt=Object.keys(ze);var Lr=.03,Qt=.15,fa=38,Nr=63,Br=.8,_r=.004,V={deep:[.96,1.04],deepFrom:-.64,deepTo:.43,driftFrom:-.75,driftTo:.64},pa=(e,t,o)=>{let n=Math.min(1,Math.max(0,(o-e)/(t-e)));return n*n*(3-2*n)},G=(e,t,o)=>e+(t-e)*o;function Or(e){let t=1/0;for(let o=0;o<512;o++){let n=-e.half+2*e.half*o/511,a=n/e.half,r=e.depth*G(V.deep[0],V.deep[1],pa(V.deepFrom,V.deepTo,a)),l=e.drift*e.wide*G(1,-1,pa(V.driftFrom,V.driftTo,a));for(let u=0;u<32;u++){let s=2*Math.PI*u/32;t=Math.min(t,Math.hypot(e.widths[o]*Math.cos(s),n-e.pivot,l+e.widths[o]*r*Math.sin(s)))}}return t*Br-_r}function De(e,t){return ze[t].neck<=Or(ie[e])}var Us=mt.flatMap(e=>bt.filter(t=>De(e,t)).map(t=>({head:e,body:t}))),he={keeper:{head:"small",body:"mountain",sink:.045},visitor:{head:"capsule",body:"slight",sink:.03},sprout:{head:"big",body:"slight",sink:.035},sentinel:{head:"block",body:"square",sink:.01},lantern:{head:"pebble",body:"column",sink:.03},flame:{head:"drop",body:"taper",sink:.03},warden:{head:"dome",body:"square",sink:.03}},eo=Object.keys(he);function Ir(e){var t;return(t=eo.find(o=>he[o].head===e.head&&he[o].body===e.body))!=null?t:null}var to=.775,yt=.19,Dr=.88,Zt=180,ma=(e,t)=>{let o=Math.min(1,Math.max(0,t))*(e.length-1),n=Math.min(e.length-2,Math.floor(o));return G(e[n],e[n+1],o-n)};function Cr(e,t,o){let n=to*o,a=t-yt*t,r=new Float32Array(Zt+1);for(let l=0;l<=Zt;l++){let u=Math.PI*l/Zt,s=Math.sin(u)*n,h=Math.cos(u)*a,i=0,c=4;for(let b=0;b<24;b++){let p=.5*(i+c);Math.abs(h*p)<=t&&s*p<=ma(e,(h*p+t)/(2*t))?i=p:c=p}r[l]=Math.min(1,Dr*i)}return r}function oo(e,t){return ma(e.pulls,Math.abs(t-2*Math.PI*Math.round(t/(2*Math.PI)))/Math.PI)}function no(e){let t=ie[e.head],o=ze[e.body],n=Ir(e),a=Math.min(-t.half+(n?he[n].sink:Lr),t.pivot),r=Float32Array.from(t.widths),l={wide:t.wide,half:t.half,pivot:t.pivot,depth:t.depth,drift:t.drift,eyes:w({},t.eyes),top:a,base:a+o.base-o.top,neck:o.neck,widest:o.widest,head:r,full:Float32Array.from(t.full),body:Float32Array.from(o.widths),turn:fa,pulls:Cr(r,t.half,t.wide)},u=Math.asin(Math.min(1,t.eyes.x/ya(l,t.eyes.y)))*180/Math.PI;return l.turn=Math.min(fa,Nr-u),l}function ba(e,t,o){let n=(r,l)=>r.map((u,s)=>G(u,l[s],o)),a={};for(let r of Object.keys(e.eyes))a[r]=G(e.eyes[r],t.eyes[r],o);return{wide:G(e.wide,t.wide,o),half:G(e.half,t.half,o),pivot:G(e.pivot,t.pivot,o),depth:G(e.depth,t.depth,o),drift:G(e.drift,t.drift,o),eyes:a,top:G(e.top,t.top,o),base:G(e.base,t.base,o),neck:G(e.neck,t.neck,o),widest:G(e.widest,t.widest,o),head:n(e.head,t.head),full:n(e.full,t.full),body:n(e.body,t.body),turn:G(e.turn,t.turn,o),pulls:n(e.pulls,t.pulls)}}function ya(e,t){let o=Math.min(1,Math.max(0,(t+e.half)/(2*e.half)))*511,n=Math.min(510,Math.floor(o));return G(e.head[n],e.head[n+1],o-n)}function ga(e,t){for(let o=511;o>0;o--){if(e.head[o-1]>=t){let n=e.head[o-1]-e.head[o],a=n>1e-6?(e.head[o-1]-t)/n:0;return-e.half+2*e.half*(o-1+Math.min(1,Math.max(0,a)))/511}if(e.head[o-1]<e.head[o])return-e.half+2*e.half*o/511}return-e.half}function wa(e,t){let{x:o,y:n,halfWide:a,halfTall:r}=e.eyes,l=1/0;for(let h of[n-r,n,n+r])l=Math.min(l,ya(e,h));let u=(l-.008-o-t)/a,s=(o-.004)/a;return Math.max(.3,Math.min(u,s))}function ao(e,t=new Uint8Array(512*3*4)){let o=1e-6,n=1e-6;for(let r=0;r<512;r++)o=Math.max(o,e.head[r]*e.head[r],e.full[r]*e.full[r]),n=Math.max(n,e.body[r]);return[{values:e.head,range:o,power:2},{values:e.full,range:o,power:2},{values:e.body,range:n,power:1}].forEach(({values:r,range:l,power:u},s)=>{for(let h=0;h<512;h++){let i=Math.round(Math.min(Math.max(r[h]**u/l,0),1)*65535),c=(s*512+h)*4;t[c]=i>>8,t[c+1]=i&255,t[c+3]=255}}),{width:512,height:3,bytes:t,headRange:o,bodyRange:n}}var ce=13,Ce={place:{hz:1.25,damping:.42},aim:{hz:3.4,damping:.35},length:{hz:3.8,damping:.32}},Hr=9,Wr=.13,qr=3,$r=.01,Yr=.2,Gr=.8;function va(){return{blobs:Array.from({length:ce},()=>({place:0,placeSpeed:0,aim:0,aimSpeed:0,length:0,lengthSpeed:0,root:0,tip:0}))}}var Aa=e=>e-Math.floor(e),ro=(e,t)=>Aa(Math.sin(e*127.1+t*311.7)*43758.5453),Ma=(e,t,o)=>{let n=Math.min(1,Math.max(0,(o-e)/(t-e)));return n*n*(3-2*n)},gt=(e,t,o)=>e+(t-e)*o,xa=e=>e-2*Math.PI*Math.round(e/(2*Math.PI));function ka(e,t,o){let n=e.pivot+(e.half-e.pivot)*o,a=e.pivot-(e.half+e.pivot)*o,r=yt*e.half;return{top:n,x:to*e.wide*t,y:.5*(n-a)-r,middle:.5*(n+a),inset:r}}var Sa=e=>Math.sqrt(e.wide*e.half)/rt;function wt(e,t,o){let n=oo(e,o);return{x:Math.sin(o)*t.x*n,y:t.middle+Math.cos(o)*t.y*n}}function Ur(e,t,o){let n=Math.sign(o),a=Math.asin(Math.max(-.99,Math.min(.99,o/t.x)));if(oo(e,a)>=1)return a;let r=0,l=Math.PI/2;for(let u=0;u<20;u++){let s=.5*(r+l);wt(e,t,s).x<Math.abs(o)?r=s:l=s}return n*.5*(r+l)}function Xr(e,t,o,n,a,r){let l=Math.max(1,Math.round(e.sproutCount)),u=ka(o,n,a),s=Sa(o),h=o.wide*n,c=2*Math.min(e.sproutSpread*h,.97*wt(o,u,Math.PI/2).x*l/Math.max(l-1,1))/l,b=t*e.sproutBeat,p=[];for(let d=0;d<l;d++){let y=d-.5*(l-1),g=y*c,v=Ur(o,u,g),m=wt(o,u,v).y,f=o.pivot+(ga(o,Math.abs(g)/n)-o.pivot)*a,M=.5+.5*Math.sin(b*.6-Math.abs(y)*.9),x=.5*M*M*M+.3*Math.sin(b*1.3+y*2.4)+.2*Math.sin(b*2.9+y*5.1),T=e.sproutTall*s*(1+x),F=f+Math.min(Math.max(u.top+T-f,0),qr*T)*r,P=Math.max(F-m,0),H=Math.min(e.sproutFat*s,.48*c)*Math.min(P/Math.max(F-f,.004),4);p.push({place:v,aim:-v+.1*Math.sin(b*.5+y*1.7),length:P,root:H,tip:0})}return p}function jr(e,t,o,n){let a=Math.max(1,Math.min(ce,Math.round(e.sproutCount))),r=t*e.sproutBeat,l=Sa(o),u=Math.pow(n,.75),s=[];for(let h=0;h<a;h++){let i=h-.5*(a-1),c=r*.33+i*.37+.6*Math.sin(r*.11+i),b=gt(ro(Math.floor(c),i+9),ro(Math.floor(c)+1,i+9),Ma(0,.18,Aa(c))),p=gt(Math.sin(r+i*2.1),2*b-1,e.sproutJolt),d=gt(.12*Math.sin(r*.5+i*1.9),.5*(ro(Math.floor(c+.4),i+31)-.5),e.sproutJolt),y=e.sproutAt+i*e.sproutSpread,g=e.sproutAt+i*e.sproutSpread*1.25+d,v=Math.atan2(Math.sin(g)+.9*e.sproutDroop,Math.cos(g)-.7*e.sproutDroop),m=e.sproutTall*l*n*(.85+.25*Math.sin(i*4.1+1))*(1+gt(.1,.55,e.sproutJolt)*p)+yt*o.half;s.push({place:xa(y),aim:xa(v-y),length:m,root:e.sproutFat*l*u,tip:e.sproutBud*l*u})}return s}function Vr(e,t,o,n,a,r){let l=(e.sproutUp>=.5?Xr(e,t,o,n,a,r):jr(e,t,o,r)).sort((h,i)=>h.place-i.place),u=[],s=l.filter(h=>Math.abs(h.place)>Math.PI-.05);for(let h of s)u.push(S(w({},h),{place:-Math.PI}));for(let h of l)s.includes(h)||u.push(h);for(let h of s)u.push(S(w({},h),{place:Math.PI}));return Array.from({length:ce},(h,i)=>u[Math.min(u.length-1,Math.floor((i+.5)/ce*u.length))])}function so(e,t,o,n,a,r){let l=2*Math.PI*n,u=t+(l*l*(o-e)-2*a*l*t)*r;return[e+u*r,u]}function Ta(e,t,o,n,a,r,l,u,s){let h=Ma(Yr,Gr,t.sprout)*Math.min(1,Math.max(0,l)),i=h>$r,c=i?Vr(t,o,n,a,r,h):null,b=u?1:Math.max(1,Math.ceil(s*120)),p=s/b;e.blobs.forEach((d,y)=>{let g=c?c[y]:{place:d.place,aim:d.aim,length:0,root:d.root,tip:d.tip};if((u||d.length<.004&&d.lengthSpeed<=0&&i)&&(d.place=g.place,d.aim=g.aim,d.root=g.root,d.tip=g.tip,d.placeSpeed=d.aimSpeed=0,u)){d.length=g.length,d.lengthSpeed=0;return}let v=1+.22*Math.sin(y*2.4+1);for(let f=0;f<b;f++)[d.place,d.placeSpeed]=so(d.place,d.placeSpeed,g.place,Ce.place.hz*v,Ce.place.damping,p),[d.aim,d.aimSpeed]=so(d.aim,d.aimSpeed,g.aim,Ce.aim.hz*v,Ce.aim.damping,p),[d.length,d.lengthSpeed]=so(d.length,d.lengthSpeed,g.length,Ce.length.hz*v,Ce.length.damping,p),d.length<0&&(d.length=0,d.lengthSpeed=0);let m=Math.exp(-s*Hr);d.root=g.root+(d.root-g.root)*m,d.tip=g.tip+(d.tip-g.tip)*m})}function Ea(e,t,o,n,a,r,l,u){let s=ka(t,n,a),h=Math.cos(o[0]),i=-Math.sin(o[0]),c=Math.cos(o[1]),b=-Math.sin(o[1]),p=Math.cos(o[2]),d=Math.sin(o[2]),y=p*h,g=-p*i*b-d*c,v=d*h,m=-d*i*b+p*c,f=(T,F,P)=>{l[P]=T*y+(F-t.pivot)*v,l[P+1]=T*g+(F-t.pivot)*m+t.pivot},M=0,x=0;return e.blobs.forEach((T,F)=>{let P=T.length*r,{x:H,y:B}=wt(t,s,T.place),k=T.place+T.aim-Math.max(-1.1,Math.min(1.1,Wr*T.placeSpeed));f(H,B,F*4),f(H+Math.sin(k)*P,B+Math.cos(k)*P,F*4+2);let W=Math.min(1,Math.abs(T.placeSpeed)/4),ee=Math.min(1,P/s.inset);u[F*2]=T.root*ee,u[F*2+1]=(T.tip+.012*W*Math.min(1,Math.max(0,P-s.inset)/.03))*ee,M=Math.max(M,W),x=Math.max(x,P)}),x>.002?M:-1}var He=e=>e.toFixed(5),Fa=`
attribute vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }
`,za=`
precision highp float;
const int BLOBS = ${ce};

uniform vec2 uRes;
uniform sampler2D uOutline;  // row 0: the head's half-widths squared, chin to crown. Row 1: the same head with its fullest jaw. Row 2: body half-widths, base to top
uniform vec2 uRange;     // what a stored 1 stands for: in the head's rows, in the body's row
uniform vec4 uHead;      // the head: widest half-width, half height, height of the point it turns about, depth as a share of width
uniform float uDrift;    // how far the head's slices drift back from jaw to crown, in units
uniform vec4 uEye;       // the right eye: its centre on the head, its half-width and half height. The left eye mirrors it
uniform float uPill;     // 0 oval eyes, 1 pills with round ends
uniform vec4 uBody;      // the body: heights of the top and base of its widths, half-width of the neck, widest half-width
uniform vec2 uBallEye;   // the eyes on the ball: how much smaller they are, and their height before that shrinking
uniform vec2 uShow;      // how strongly the fine spikes pale what they stand on: on the figure, on the ball
uniform float uUnit;     // pixels in one figure unit
uniform float uLift;     // head centre above the window centre, in units
uniform float uFace;     // 0 for the bust, 1 for the face alone
uniform vec3 uTurn;      // yaw, pitch, roll in radians
uniform vec2 uOpen;      // left and right eye, 0 dash to 1 open
uniform float uEyeSize;  // eye size as a share of the head's own
uniform vec4 uEyeForm;   // width and height as shares of the head's own eye, radians the outer corner is raised by, how much larger the right eye is
uniform vec4 uLids;      // upper lid: height and its rise towards the outer corner. Lower lid: depth and rise
uniform float uSag;      // how far the shoulders drop, in units
uniform float uFur;      // how tall the fine spikes on the head and body stand, in units
uniform vec4 uBlob[BLOBS];    // what grows out of the head: each one's root and tip, in units from the head's place on screen
uniform vec2 uBlobFat[BLOBS]; // each one's half-width at its root and at its tip
uniform vec2 uBlobs;          // 1 while any of them is out, and how softly neighbours run together, in units
uniform float uGlow;
uniform float uSoft;
uniform float uBreath;   // -1 to 1
uniform vec2 uGaze;      // how far the eyes have slid across the face, in units
uniform float uSway;     // sideways shift of the shoulders, in units
uniform float uZoom;     // 1 at rest, larger when it leans in
uniform vec2 uWide;      // how much wider than at rest: head, shoulders
uniform float uTall;     // how much taller than at rest the head is
uniform float uChin;     // 0 the head's own jaw, 1 its fullest
uniform vec2 uReach;     // how far the head pushes out towards what it looks at, in units

// Set once a pixel in main(): how full the jaw is. It is uChin at rest and fullest as the head becomes the ball.
float gChin;

uniform float uClock;    // seconds

${aa}
${ia}

mat3 turnMatrix(vec3 turn) {
  float cy = cos(turn.x), sy = -sin(turn.x);
  float cp = cos(turn.y), sp = -sin(turn.y);
  float cr = cos(turn.z), sr = sin(turn.z);
  mat3 yaw = mat3(cy, 0.0, -sy, 0.0, 1.0, 0.0, sy, 0.0, cy);
  mat3 pitch = mat3(1.0, 0.0, 0.0, 0.0, cp, -sp, 0.0, sp, cp);
  mat3 roll = mat3(cr, sr, 0.0, -sr, cr, 0.0, 0.0, 0.0, 1.0);
  return roll * yaw * pitch;
}

// A 16-bit value read from two channels of one row, as a share of that row's
// range. Reading between samples still gives the right value, because the
// decoding is a plain weighted sum. v picks the row.
float tableAt(float along, float v) {
  float u = mix(0.5, ${511}.5, clamp(along, 0.0, 1.0)) / ${512}.0;
  vec4 texel = texture2D(uOutline, vec2(u, v));
  return (texel.r * 65280.0 + texel.g * 255.0) / 65535.0;
}

// The head's rows hold widths squared. Near the crown and the chin the width
// goes as a square root, so its square runs straight between samples and the
// ends come out round instead of pointed. Rows 0 and 1 are the head's own jaw
// and its fullest. A feeling fills the jaw out by reading between the two
// rows, which blends them.
float headWidth(float y) {
  return sqrt(tableAt((y + uHead.y) / (2.0 * uHead.y), (0.5 + gChin) / 3.0) * uRange.x);
}

// The shoulders widen from the neck out, so the neck keeps its own width.
// Above the top of its widths the body carries on at the width of its neck.
float bodyWidth(float y) {
  float own = tableAt((y - uBody.y) / (uBody.x - uBody.y), 5.0 / 6.0) * uRange.y;
  return uBody.z + (own - uBody.z) * uWide.y;
}

// How deep each level slice is for its width, and where its middle sits front
// to back. The slices are a little deeper towards the crown.
vec2 depthAt(float y) {
  float share = y / uHead.y;
  return vec2(
    uHead.w * mix(${He(V.deep[0])}, ${He(V.deep[1])}, smoothstep(${He(V.deepFrom)}, ${He(V.deepTo)}, share)),
    uDrift * mix(1.0, -1.0, smoothstep(${He(V.driftFrom)}, ${He(V.driftTo)}, share)));
}

// How fast the width squared changes with height. The width itself turns
// straight down at the crown and the chin, where its slope has no limit. Its
// square stays smooth there, so the distance and the facing are built on it.
float headSquareSlope(float y) {
  float reach = 0.032 * uHead.y;
  float low = max(y - reach, -uHead.y);
  float high = min(y + reach, uHead.y);
  float a = headWidth(low);
  float b = headWidth(high);
  return (b * b - a * a) / (high - low);
}

// A taller head is the resting head stretched up and down from the point it
// turns about, so it stays seated on the neck. This maps a point on the
// stretched head back to the resting one.
vec3 unstretch(vec3 p) {
  return vec3(p.x, uHead.z + (p.y - uHead.z) / uTall, p.z);
}

// The head seen from the front is exactly its outline. Each level slice is an
// oval of the outline's width.
float headDistance(vec3 p) {
  p = unstretch(p);
  float y = clamp(p.y, -uHead.y, uHead.y);
  float w = headWidth(y);
  float lean = headSquareSlope(y);
  vec2 depth = depthAt(y);
  // Widening stretches each slice sideways only. Its depth stays as it was.
  float r = length(vec2(p.x / uWide.x, (p.z - depth.y) / depth.x));
  float d = (r * r - w * w) / max(sqrt(4.0 * r * r + lean * lean), 1e-4) * min(min(depth.x, uWide.x), min(uTall, 1.0));
  float past = abs(p.y) - uHead.y;
  return past > 0.0 ? length(vec2(max(d, 0.0), past)) : d;
}

// Which way the surface faces, worked out from the slice's oval and the slope
// of the width. Differencing headDistance would difference that slope a second
// time and every bump in a drawn outline would show in the shading.
vec3 headNormal(vec3 p) {
  p = unstretch(p);
  float y = clamp(p.y, -uHead.y, uHead.y);
  vec2 depth = depthAt(y);
  vec2 q = vec2(p.x / uWide.x, (p.z - depth.y) / depth.x);
  float reach = 0.054 * uHead.y;
  vec2 above = depthAt(y + reach);
  vec2 below = depthAt(y - reach);
  float drift = ((p.z - above.y) / above.x - (p.z - below.y) / below.x) / (2.0 * reach);
  return normalize(vec3(2.0 * q.x / uWide.x, (2.0 * q.y * drift - headSquareSlope(y)) / uTall, 2.0 * q.y / depth.x));
}

// Set once a pixel in main(): a bulge that travels up through the head as the
// body arrives in it, and the height it has reached.
float gSwell;
float gSwellAt;

// What grows out of the head. Each is a tapered stroke from a root inside the
// head to a tip, drawn flat behind the head and measured once a pixel.
// sprouts.ts moves them. Returns the distance to the nearest in units, and how
// far along it the pixel is from root to tip.
vec2 sproutDistance(vec2 q, vec2 centre, vec2 frame) {
  float d = 1.0;
  float along = 0.0;
  float k = uBlobs.y;
  for (int i = 0; i < BLOBS; i++) {
    vec2 pa = q - uBlob[i].xy;
    vec2 ba = uBlob[i].zw - uBlob[i].xy;
    // When a spring overshoots, ease the tip into the last tenth of the portrait.
    if (uFace > 0.5) {
      vec2 tip = uBlob[i].zw + centre;
      vec2 past = max(abs(tip) + uBlobFat[i].y - 0.9 * frame, vec2(0.0));
      ba -= sign(tip) * past * past / (past + 0.05 * frame);
    }
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-7), 0.0, 1.0);
    float one = length(pa - ba * h) - mix(uBlobFat[i].x, uBlobFat[i].y, h);
    // Neighbours run together like drops.
    float w = clamp(0.5 + 0.5 * (d - one) / k, 0.0, 1.0);
    along = mix(along, h, w);
    d = mix(d, one, w) - k * w * (1.0 - w);
  }
  return vec2(d, along);
}

// The head on its way to becoming the ball. Each is measured in its own frame and the two are blended.
float figureDistance(vec3 local) {
  float d = gShape <= 0.0 ? headDistance(local)
    : gShape >= 1.0 ? ballDistance(gSpin * local)
    : mix(headDistance(local), ballDistance(gSpin * local), gShape);
  if (gSwell <= 0.0) return d;
  float off = (local.y - gSwellAt) / (0.48 * uHead.y);
  return d - gSwell * exp(-off * off);
}

float roundBox(vec2 p, vec2 half_, float radius) {
  vec2 q = abs(p) - half_ + radius;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}

// The neck and shoulders, from the body's widths. The neck carries on up
// behind the head, so no gap opens under the jaw.
// The neck ends in a round cap centred at the height given, the point the head
// turns about. That point is deep inside the head, further from its surface
// than the cap is wide, so the head covers the neck's end at every turn.
float bodyDistance(vec2 p, float top) {
  float past = p.y - top;
  if (past > 0.0) return length(vec2(p.x, past)) - bodyWidth(top);
  float w = bodyWidth(p.y);
  float slope = (bodyWidth(p.y + 0.004) - bodyWidth(p.y - 0.004)) / 0.008;
  return (abs(p.x) - w) / sqrt(1.0 + slope * slope);
}

// Where a point of the figure is for the waves: the whole figure bent round as
// if it were part of a ball, so one wave runs through the body and the head.
vec3 waveAt(vec2 fig) {
  return normalize(vec3(fig.x * 1.7, (fig.y - uBody.x + 0.05) * 2.3, 0.5));
}

// One eye. Returns the solid core in x and the glow round it in y.
// side is -1 for the left eye and 1 for the right. An open eye is the head's
// own eye, an oval or a pill, turned about its middle and cut flat by
// a lid above and a lid below when the feeling brings them in. A shut one is a
// level dash.
vec2 eye(vec2 at, float side, float open, float aa) {
  // With an uneven pair the right eye grows and the left shrinks a little.
  vec2 own = uEye.zw * uEyeSize * (1.0 + uEyeForm.w * (side > 0.0 ? 1.0 : -0.4));
  // One length for the eye's size whatever its shape.
  float mean = sqrt(own.x * own.y);
  float lean = -side * uEyeForm.z * open;
  float c = cos(lean), s = sin(lean);
  at = mat2(c, s, -s, c) * at;
  vec2 half_ = vec2(mix(max(own.x, 1.2 * mean), own.x * uEyeForm.x, open), mix(0.16 * mean, own.y * uEyeForm.y, open));
  float box = roundBox(at, half_, min(half_.x, half_.y));
  float oval = (length(at / half_) - 1.0) * min(half_.x, half_.y);
  float awake = smoothstep(0.2, 0.8, open);
  float d = mix(box, mix(oval, box, uPill), awake);
  // The lids, measured on the eye's own size. out_ runs from -1 at the inner corner to 1 at the outer.
  float out_ = side * at.x / own.x;
  float rise = own.y / 1.22;
  float upper = at.y - rise * (mix(2.0, uLids.x, awake) + uLids.y * out_);
  float lower = rise * (uLids.w * out_ - mix(2.0, uLids.z, awake)) - at.y;
  float blend = 0.25 * min(own.x, rise);
  d = smax(smax(d, upper, blend), lower, blend);
  return vec2(1.0 - smoothstep(-aa, aa, d), exp(-max(d, 0.0) / (0.6 * mean)));
}

vec4 bodyLayer(vec2 p, vec3 headAt, vec3 pivot, float soft, float needles, float px) {
  if (uFace > 0.5) return vec4(0.0);
  float top = uBody.x;
  float rise = smoothstep(0.0, 0.62, uBall);
  // The flat body. The neck bends from the shoulders to the point the head
  // turns about, which moves as the head pushes out towards what it looks at.
  vec2 bp = p;
  bp.x -= uSway * smoothstep(top - 0.58, top - 0.13, p.y);
  vec2 nape = pivot.xy + headAt.xy;
  float bend = top - 0.19;
  float up = clamp((p.y - bend) / (nape.y - bend), 0.0, 1.0);
  bp.x -= (nape.x - uSway) * up * up * (3.0 - 2.0 * up);
  bp.y -= uBreath * 0.004 * smoothstep(top - 0.03, top - 0.33, p.y);
  // The shoulders drop or hunch, from just inside the neck's width out to the body's widest. The neck stays where it is.
  bp.y += uSag * smoothstep(0.7 * uBody.z, max(0.85 * uBody.w, uBody.z + 0.05), abs(bp.x));
  // The body's top stays below the point the head turns about. A head that sinks further pushes the body down with it, so the neck's cap never takes a shoulder's width.
  bp.y += max(top - nape.y, 0.0);
  float capY = max(nape.y, top);
  float bd = bodyDistance(bp, capY);
  // Where the body's colour is read. It runs upwards as the body does.
  vec2 cp = bp;
  // How far the rim that gathers the body starts from the head: past the bottom of the bust.
  float reach0 = 0.57 - top;
  if (rise > 0.0) {
    // What is left of the body lies inside a rim that closes in on the head
    // from below, so the base lifts first. The rim wobbles as it comes.
    vec2 off = p - headAt.xy;
    float away = length(off);
    float round_ = atan(off.x, -off.y);
    float reach = mix(reach0, 0.0, rise);
    float rim = reach * (1.0 + smoothstep(0.0, 0.2, rise) * (0.07 * sin(3.0 * round_ + 9.0 * uBall) + 0.04 * sin(5.0 * round_ - 14.0 * uBall + 1.0)));
    // The shoulders draw in towards the neck as the body runs up it.
    float slim = mix(1.0, 0.5, smoothstep(0.15, 0.9, rise));
    cp = vec2(bp.x / slim, bp.y - 0.3 * rise);
    bd = bodyDistance(vec2(bp.x / slim, bp.y), capY) * slim;
    // Joined softly, so there is no corner where the rim meets the sides.
    bd = smax(bd, away - rim, 0.07);
    // A bead hangs where the rim is lowest and rides up with it.
    float fat = 0.08 * sin(3.1416 * smoothstep(0.1, 1.0, rise));
    if (fat > 0.0) bd = smin(bd, length(off - vec2(0.04 * sin(7.0 * uBall), fat - reach)) - fat, 0.06);
  }
  // The soft edge lies inside the outline, so the figure fades out by the line.
  float bodyAlpha = 1.0 - smoothstep(-soft, soft * 0.25, bd);
  // The bust fades out at the bottom. The fade goes as the rim comes up through it, and the rim is its bottom edge from then on.
  float fade = smoothstep(top - 0.45, top - 0.23, p.y);
  bodyAlpha *= mix(fade, 1.0, 1.0 - smoothstep(reach0 - 0.32, reach0 - 0.08, mix(reach0, 0.0, rise))) * (1.0 - smoothstep(0.85, 1.0, rise));
  // The body's colours are pushed along the way the feeling flows and round its middle.
  {
    vec2 middle = vec2(0.0, top - 0.23);
    float twist = uFlow.z * 0.5 * sin(uFlowed.z * 1.7 - 5.0 * length(cp - middle));
    cp += 0.07 * vec2(
      uFlow.x * sin(7.0 * cp.x - 3.0 * uFlowed.x + 3.0 * cp.y) - twist * (cp.y - middle.y),
      uFlow.y * sin(7.0 * cp.y - 3.0 * uFlowed.y + 3.0 * cp.x) + twist * cp.x);
  }
  vec3 bodyColor = bodyColour(cp);
  // The ball's fine spikes, on the body too. The body is flat, so they are
  // drawn flat: a lattice of pale dots across it, and spikes along its outline
  // that stand out square to it. The same waves lift them.
  float fur = uFur * (1.0 - smoothstep(0.0, 0.25, rise));
  if (fur > 0.0 && bd < fur + 2.0 * px) {
    float pitch = uSpike.x * uBallR;
    vec3 round_ = waveAt(p);
    if (needles > 0.0 && bd > -min(soft, 0.0025)) {
      const float e = 0.003;
      vec2 out_ = normalize(vec2(
        bodyDistance(bp + vec2(e, 0.0), capY) - bodyDistance(bp - vec2(e, 0.0), capY),
        bodyDistance(bp + vec2(0.0, e), capY) - bodyDistance(bp - vec2(0.0, e), capY)) + 1e-6);
      float along = dot(bp, vec2(-out_.y, out_.x)) / pitch;
      float nearest_ = floor(along + 0.5);
      float tall = fur * furLift(round_, hash2(vec2(nearest_, floor(bp.y * 9.0) + 40.0)));
      float gap = spikeGap(abs(along - nearest_) * pitch, max(bd, 0.0), tall);
      // A spike only a pixel or two tall reads as a rough edge, so it is left out until it is tall enough to read as a point.
      float spike = needles * (1.0 - smoothstep(0.0, 1.2 * px, gap)) * fade * smoothstep(2.0 * px, 5.0 * px, tall);
      bodyColor = mix(bodyColor, vec3(1.0), 0.6 * spike * clamp(bd / max(fur, 1e-4), 0.0, 1.0));
      bodyAlpha = max(bodyAlpha, spike);
    }
    if (bd < 0.0) {
      vec2 q = bp / pitch;
      float row = floor(q.y / 0.866 + 0.5);
      q.x -= 0.5 * mod(row, 2.0);
      vec2 middle = vec2(floor(q.x + 0.5), row);
      float off = length(vec2(q.x - middle.x, q.y - row * 0.866)) / (0.5 * SPIKE_FILL);
      float lift = furLift(round_, hash2(middle + 23.0));
      bodyColor = mix(bodyColor, vec3(1.0), 0.6 * uShow.x * (fur / max(uFur, 1e-4)) * lift * max(1.0 - off, 0.0) * smoothstep(0.0, -2.0 * pitch, bd));
    }
  }
  return vec4(bodyColor * bodyAlpha, bodyAlpha);
}

void main() {
  vec2 p = (gl_FragCoord.xy - 0.5 * uRes) / uUnit - vec2(0.0, uLift);
  // A close portrait leans in about its centre. The bust leans in about the neck.
  vec2 root = uFace > 0.5 ? vec2(0.0) : vec2(0.0, uBody.x - 0.13);
  float zoom = uFace > 0.5 ? mix(1.0, uZoom, 0.25) : uZoom;
  p = (p - root) / zoom + root;
  float px = 1.0 / (uUnit * zoom);
  // The fade grows faster than the setting, so its top end is a wide haze. At 0.5 it is 0.0025 units.
  float soft = 0.0025 * pow(2.0 * uSoft, 1.5);
  // The fine spikes along the outline are hard-edged. They thin away as the edge is made softer, or they would fill the fade in.
  float needles = 1.0 - smoothstep(0.0025, 0.012, soft);
  // How far past 0.5 the edge has been softened, 0 to 1.
  float hazy = smoothstep(0.0025, 0.037, soft);

  mat3 turn = turnMatrix(uTurn);
  // Gathering into the ball. The base of the body lifts first and the body
  // runs up into the head. The head swells as it arrives, then rounds off into
  // the ball where it is. The spikes come out last.
  // The jaw fills out once the body has gone in, so the blend into the ball has no point at the bottom.
  gChin = clamp(mix(uChin, 1.0, smoothstep(0.56, 0.76, uBall)), 0.0, 1.0);
  gShape = smoothstep(0.48, 0.9, uBall);
  gSpin = spinMatrix(uSpin);
  gGrow = smoothstep(0.9, 1.0, uBall);
  // Only the bust has a body to gather into the head.
  gSwell = uFace > 0.5 ? 0.0 : 0.23 * uHead.x * smoothstep(0.36, 0.56, uBall) * (1.0 - smoothstep(0.6, 0.88, uBall));
  gSwellAt = uHead.y * mix(-1.07, 0.75, smoothstep(0.36, 0.8, uBall));
  // The eyes shrink to fit the ball's face and sit near its middle.
  float eyeScale = mix(1.0, uBallEye.x, gShape);
  float eyeY = mix(uHead.z + (uEye.y - uHead.z) * uTall, uBallEye.y, gShape);
  vec2 eyeLeft = uGaze + vec2(-uEye.x * uWide.x, eyeY);
  vec2 eyeRight = uGaze + vec2(uEye.x * uWide.x, eyeY);
  gEyeLeft = eyeLeft * eyeScale;
  gEyeRight = eyeRight * eyeScale;
  gEyeClear = (1.1 * max(uEye.z * uEyeForm.x, uEye.w * uEyeForm.y) * uEyeSize + 0.012) * eyeScale;
  vec3 headAt = mix(vec3(uSway + uReach.x, uReach.y, 0.0), vec3(BALL_AT, 0.0), smoothstep(0.0, 0.9, uBall));
  // The ball bobs with its jiggle.
  headAt.y += 0.022 * uWobble * gShape;
  // The head turns about a point low in the skull. The ball turns about its own middle.
  vec3 pivot = vec3(0.0, uHead.z, 0.0) * (1.0 - gShape);

  // In a portrait the camera follows the middle of the turning head.
  if (uFace > 0.5) headAt.xy = (pivot * turn - pivot).xy;
  vec4 body = bodyLayer(p, headAt, pivot, soft, needles, px);
  vec3 paint = body.rgb;
  float bodyAlpha = body.a;
  float alpha = bodyAlpha;

  // The head.
  // Each step is at least STRIDE long, so a ray that skims the head still gets
  // past it within the loop and its closest pass is measured, which is what
  // draws the soft edge.
  const float START = 0.38;
  const float STRIDE = 0.008;
  // The solid head stops this far inside its outline and fades out by the line.
  float EDGE = min(soft * 0.6, 0.004);
  vec3 ro = vec3(p - headAt.xy, START);
  float t = 0.0;
  float nearest = 1.0;
  bool hit = false;
  vec3 local = vec3(0.0);
  vec3 closest = vec3(0.0);
  float headAlpha = 0.0;
  // How much of its own light a spike gives off at this pixel, 0 to 1.
  float lifted = 0.0;
  // How far the pixel is from what grows out of the head, and how far along it.
  vec2 sprout = vec2(1.0, 0.0);
  // The head's size on screen, as one length.
  float headR = sqrt(uHead.x * uHead.y);
  // Nothing of the head reaches a pixel this far from it, so the walk is skipped there.
  float headReach = 1.2 * length(vec2(uHead.x * max(uWide.x, 1.04 * uHead.w), uHead.y * max(uTall, 1.0))) + 0.4 * abs(uHead.z) + uFur + 0.04;
  bool nearHead = dot(ro.xy, ro.xy) < headReach * headReach;
  // What grows out of the head can reach further than the head's own walk is run for.
  if (uBlobs.x > 0.0 && dot(ro.xy, ro.xy) < (headReach + 0.3) * (headReach + 0.3)) {
    sprout = sproutDistance(ro.xy, headAt.xy + vec2(0.0, uLift / zoom), 0.5 * uRes * px);
  }
  if (gShape >= 1.0) {
    // The finished ball, spikes and all.
    vec3 foot;
    vec3 found = ballWalk(gSpin * (turn * ro), gSpin * (turn * vec3(0.0, 0.0, -1.0)), max(EDGE, 1.2 * px), foot);
    headAlpha = found.x;
    hit = found.x >= 1.0;
    // A risen spike glows along its whole length, most at its point.
    lifted = uShow.y * (0.3 * found.z + 0.7 * found.y);
    // Its colour is that of the ball under it, so a spike is made of the same stuff.
    local = foot * gSpin;
  } else if (nearHead) {
    for (int i = 0; i < 160; i++) {
      local = turn * (ro - vec3(0.0, 0.0, t) - pivot) + pivot;
      float d = figureDistance(local) + EDGE;
      if (d < nearest) { nearest = d; closest = local; }
      if (d < 0.0004) { hit = true; break; }
      t += max(d * 0.6, STRIDE);
      if (t > 2.0 * START) break;
    }
    // A long step can land inside the head. Walk back out to the surface.
    if (hit) {
      for (int i = 0; i < 3; i++) {
        t += figureDistance(local) + EDGE;
        local = turn * (ro - vec3(0.0, 0.0, t) - pivot) + pivot;
      }
    }
    // A ray that misses takes its colour from where it passed closest to the head.
    if (!hit) local = closest;
    headAlpha = hit ? 1.0 : 1.0 - smoothstep(0.0, EDGE, nearest);
    // The fine spikes on the head. Seen end on they are pale dots. Past the
    // outline they stand out from the point the ray passed closest to.
    float fur = uFur * (1.0 - smoothstep(0.0, 0.25, uBall));
    if (fur > 0.0 && (hit || nearest < fur + EDGE + 2.0 * px)) {
      vec3 dir = normalize(unstretch(local) + 1e-5);
      vec4 near = spikeNear(dir);
      float across = length(dir - near.xyz) / (0.5 * SPIKE_FILL * uSpike.x);
      vec3 where = waveAt(p);
      float lift = furLift(where, near.w);
      // None over the eyes.
      lift *= hit ? smoothstep(1.0, 1.7, min(length(local.xy - eyeLeft), length(local.xy - eyeRight)) / gEyeClear) : 1.0;
      if (hit) {
        lifted = uShow.x * (fur / max(uFur, 1e-4)) * lift * max(1.0 - across, 0.0);
      } else {
        // Along the outline the spikes are counted round the head's middle, so each one is a clean needle pointing outwards.
        float pitch = uSpike.x * uBallR;
        float round_ = atan(ro.x, ro.y) * headR / pitch;
        float one = floor(round_ + 0.5);
        float above = max(nearest - EDGE, 0.0);
        float tall = fur * furLift(where, hash2(vec2(one, 77.0)));
        float gap = spikeGap(abs(round_ - one) * pitch * length(ro.xy) / headR, above, tall);
        // None where the neck is behind, and none round a sprout.
        float spike = needles * (1.0 - smoothstep(0.0, 1.2 * px, gap)) * (1.0 - bodyAlpha) * smoothstep(2.0 * px, 5.0 * px, tall);
        spike *= smoothstep(0.0, 0.008, sprout.x);
        if (spike > headAlpha) {
          headAlpha = spike;
          lifted = clamp(above / fur, 0.0, 1.0);
        }
      }
    }
  }
  // What grows out of the head lies behind it and over the body. It runs softly into the head's outline.
  float joined = hit ? sprout.x : smin(sprout.x, nearest - EDGE, uBlobs.y + 0.004);
  float edge = max(EDGE, 1.2 * px);
  float sproutAlpha = uBlobs.x * (1.0 - smoothstep(-edge, 0.0, joined));
  // The head's half sizes, for placing colour.
  vec3 headHalf = vec3(uHead.x, uHead.y, 1.16 * uHead.x);
  if (sproutAlpha > 0.0) {
    // One flat tone of the head's colour where it stands, paler towards its tip.
    vec3 at = turn * (vec3(ro.xy, 0.0) - pivot) + pivot;
    vec3 tone = mix(headColour(unstretch(at) / headHalf, 0.0), vec3(1.0), 0.25 * sprout.y);
    paint = tone * sproutAlpha + paint * (1.0 - sproutAlpha);
    alpha = sproutAlpha + alpha * (1.0 - sproutAlpha);
  }
  if (headAlpha > 0.0) {
    // The ball's own frame, which spins. Its colours and eyes ride on it.
    vec3 spun = gSpin * local;
    vec3 share = mix(unstretch(local), spun, gShape) / headHalf;
    // The smooth facing sets the rim and the colour. The bumps are lit separately.
    vec3 normal = normalize(mix(headNormal(local), normalize(local + 1e-5), gShape));
    float facing = clamp((normal * turn).z, 0.0, 1.0);
    float rim = hit ? 1.0 - facing : 1.0;
    // The head hides the body behind it completely, even where its own edge pales.
    float cover = headAlpha;

    // Near a sprout the head keeps its full colour, so the two read as one piece.
    float rooted = uBlobs.x * (1.0 - smoothstep(0.0, 0.03, sprout.x));
    vec3 headColor = headColour(share, rim * (1.0 - rooted));
    // The crown pales towards its outline.
    headAlpha *= 1.0 - 0.45 * (1.0 - rooted) * rim * rim * smoothstep(-0.5, 0.5, share.y);
    // A softer edge fades the whole head out towards its outline, and lets what is behind show through the fade.
    headAlpha *= 1.0 - hazy * (1.0 - rooted) * pow(rim, mix(4.0, 1.3, hazy));
    cover = mix(cover, headAlpha, hazy);

    // No lamp falls on the ball. A spike gives off more of its own light the higher it stands.
    headColor = mix(headColor, vec3(1.0), 0.6 * lifted);
    if (hit && (gSpin * normal).z > 0.0) {
      float aa = 1.5 * px / eyeScale;
      vec2 left = eye(spun.xy / eyeScale - eyeLeft, -1.0, uOpen.x, aa);
      vec2 right = eye(spun.xy / eyeScale - eyeRight, 1.0, uOpen.y, aa);
      float glow = max(left.y, right.y) * uGlow * facing;
      float core = max(left.x, right.x);
      headColor = mix(headColor, vec3(1.0), clamp(glow * 0.75, 0.0, 1.0));
      headColor = mix(headColor, vec3(1.0), core);
      headAlpha = max(headAlpha, core);
    }
    paint = headColor * headAlpha + paint * (1.0 - cover);
    alpha = headAlpha + alpha * (1.0 - cover);
  }

  gl_FragColor = vec4(paint, alpha);
}
`;function Pa(e,t,o){var a;let n=e.createShader(t);if(!n)throw new Error("Could not create shader");if(e.shaderSource(n,o),e.compileShader(n),!e.getShaderParameter(n,e.COMPILE_STATUS))throw new Error((a=e.getShaderInfoLog(n))!=null?a:"Shader compile failed");return n}function Ra(e){var u;let t=e.createProgram();if(!t)throw new Error("Could not create program");if(e.attachShader(t,Pa(e,e.VERTEX_SHADER,Fa)),e.attachShader(t,Pa(e,e.FRAGMENT_SHADER,za)),e.linkProgram(t),!e.getProgramParameter(t,e.LINK_STATUS))throw new Error((u=e.getProgramInfoLog(t))!=null?u:"Program link failed");e.useProgram(t);let o=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,o),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW);let n=e.getAttribLocation(t,"aPos");e.enableVertexAttribArray(n),e.vertexAttribPointer(n,2,e.FLOAT,!1,0,0);let a=new Map,r=s=>{var h;return a.has(s)||a.set(s,e.getUniformLocation(t,s)),(h=a.get(s))!=null?h:null},l=new Map;return{set(s,h,i,c,b){let p=r(s);i===void 0?e.uniform1f(p,h):c===void 0?e.uniform2f(p,h,i):b===void 0?e.uniform3f(p,h,i,c):e.uniform4f(p,h,i,c,b)},table(s,h,i,c,b){var p,d;e.activeTexture(e.TEXTURE0+h),l.has(h)||(l.set(h,e.createTexture()),e.bindTexture(e.TEXTURE_2D,(p=l.get(h))!=null?p:null),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.uniform1i(r(s),h)),e.bindTexture(e.TEXTURE_2D,(d=l.get(h))!=null?d:null),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,i,c,0,e.RGBA,e.UNSIGNED_BYTE,b)},setList(s,h,i){let c=r(s);h===2?e.uniform2fv(c,i):h===3?e.uniform3fv(c,i):e.uniform4fv(c,i)}}}var K={calm:{pleasure:.7,arousal:-1,dominance:.4},warm:{pleasure:.5,arousal:0,dominance:.25},curious:{pleasure:1,arousal:1,dominance:-1},unsure:{pleasure:-.25,arousal:.25,dominance:-.5},delighted:{pleasure:1,arousal:1,dominance:1},startled:{pleasure:-1,arousal:1,dominance:-1},angry:{pleasure:-1,arousal:1,dominance:1},deflated:{pleasure:-1,arousal:-1,dominance:-1},docile:{pleasure:1,arousal:-1,dominance:-1},disdainful:{pleasure:-1,arousal:-1,dominance:1},neutral:{pleasure:0,arousal:0,dominance:0}},Kr=4,Jr=1e-4,xt=(e,t)=>Math.hypot(e.pleasure-t.pleasure,e.arousal-t.arousal,e.dominance-t.dominance),io=e=>Math.min(1,Math.max(-1,e)),lo=e=>({pleasure:io(e.pleasure),arousal:io(e.arousal),dominance:io(e.dominance)});function La(e){let t=D[0];for(let o of D)xt(e,K[o])<xt(e,K[t])&&(t=o);return t}function Zr(e){let t={},o=D.find(a=>xt(e,K[a])<Jr),n=0;for(let a of D)t[a]=o?a===o?1:0:1/Math.pow(xt(e,K[a]),Kr),n+=t[a];for(let a of D)t[a]/=n;return t}var Qr=["sproutAt","sproutSpread","sproutTall","sproutFat","sproutBud","sproutBeat","sproutDroop","sproutCount","sproutUp","sproutJolt"];function uo(e,t){if(!t)return e;let o=w({},e);for(let n of D)t[n]&&(o[n]=w(w({},e[n]),t[n]));return o}function vt(e,t,o=me){let n=Zr(e),a=o[D[0]];for(let u of Object.keys(a)){let s=a[u];if(typeof s=="number"){let h=0;for(let i of D)h+=n[i]*o[i][u];t[u]=h}else{let h=t[u];for(let i=0;i<s.length;i++){let c=0;for(let b of D)c+=n[b]*o[b][u][i];h[i]=c}}}let r=0,l=null;for(let u of D){let s=n[u]*o[u].sprout;s>r&&(r=s,l=o[u])}if(l)for(let u of Qr)t[u]=l[u];return t}function je(e){if(typeof e!="string")return lo(e);let t=K[e];if(!t)throw new Error(`visi: no feeling named "${e}"`);return w({},t)}var de=(e,t,o)=>Math.min(o,Math.max(t,e)),es=1/120;function co({width:e,height:t}){return Math.min(t*_t.height,e*_t.width)}function Ba(e,t){return{x:e.width/2,y:e.height/2-t*co(e)}}function _a(e,t,o){if(!e)return null;let n=Ba(t,o),a=Math.max(1,t.width,t.height)/2;return{x:de((e.x-n.x)/a,-1,1),y:de((n.y-e.y)/a,-1,1)}}function Oa(e,t,o){let n=Ba(t,o),a=e.x-n.x,r=n.y-e.y,l=Math.max(t.width/2,t.height/2,Math.abs(a),Math.abs(r),1);return{x:a/l,y:r/l}}function Pe(e,t,o,n){return t+(e-t)*Math.exp(-o*n)}function Na(e,t,o,{hz:n,damping:a},r,l){let u=2*Math.PI*n*r,s=t+(u*u*(o-e)-2*a*u*t)*l;return[e+s*l,s]}function ho(e,t,o,n,a,r){[e.x,t.x]=Na(e.x,t.x,o.x,n,a,r),[e.y,t.y]=Na(e.y,t.y,o.y,n,a,r)}function fo(){return{seen:null,drift:{x:0,y:0},interest:0,focus:{x:0,y:0},head:{x:0,y:0},headSpeed:{x:0,y:0},gaze:{x:0,y:0},gazeSpeed:{x:0,y:0},body:{x:0,y:0},bodySpeed:{x:0,y:0},tilt:0,openLeft:1,openRight:1}}function ts(e,t,o,n,a,r,l){let u=t&&e.seen?{x:(t.x-e.seen.x)/r,y:(t.y-e.seen.y)/r}:{x:0,y:0};e.drift.x=Pe(e.drift.x,u.x,r,18),e.drift.y=Pe(e.drift.y,u.y,r,18),e.seen=t?w({},t):null;let s=Math.min(Math.hypot(e.drift.x,e.drift.y),3),h=t||l?o.rest:0;e.interest+=(o.notice*s*(1-e.interest)-o.bore*(e.interest-h))*r,e.interest=de(e.interest,0,1);let i=de(e.interest/.3,0,1),c=l!=null?l:t?{x:(t.x+e.drift.x*o.lead)*i,y:(t.y+e.drift.y*o.lead)*i}:{x:0,y:0},b=o.focusRate*a*(l?2:.2+e.interest);e.focus.x=Pe(e.focus.x,de(c.x,-1.2,1.2),r,b),e.focus.y=Pe(e.focus.y,de(c.y,-1.2,1.2),r,b),ho(e.head,e.headSpeed,{x:e.focus.x*o.head.gain,y:e.focus.y*o.head.gain},o.head,a,r),ho(e.body,e.bodySpeed,{x:e.focus.x*o.body.gain,y:e.focus.y*o.body.gain},o.body,a,r);let p={x:de((e.focus.x-e.head.x)*2.2,-1,1),y:de((e.focus.y-e.head.y)*2.2,-1,1)};ho(e.gaze,e.gazeSpeed,p,o.eyes,a,r),e.tilt=Pe(e.tilt,o.tilt*e.interest*de(e.focus.x*3,-1,1),r,3*a),e.openLeft=Pe(e.openLeft,n[0],r,n[0]<e.openLeft?Ye.shut:Ye.open),e.openRight=Pe(e.openRight,n[1],r,n[1]<e.openRight?Ye.shut:Ye.open)}function Ia(e,t,o,n,a,r,l=null){if(r<=0)return;let u=Math.max(1,Math.ceil(r/es));for(let s=0;s<u;s++)ts(e,l?null:t,o,n,a,r/u,l)}function At(e,t,o=Math.random){return{next:e+t[0]+o()*(t[1]-t[0]),until:0}}function Da(e,t,o){e.until=t+Ot,e.next=Math.max(e.next,t+o[0])}function Ca(e,t,o,n=Math.random){return e.next-t>o[1]&&(e.next=At(t,o,n).next),t>=e.next&&(e.until=t+Ot,e.next=At(t,o,n).next),t<e.until}var os=.35,po=.5,ns=["turn","tint","feelings"],as=/^#([0-9a-f]{3}|[0-9a-f]{6})$/i,mo=e=>typeof e=="string"?`"${e}"`:String(e);function Ha(e,t){if(typeof e!="string"||!as.test(e))throw new Error(`visi: ${t} is ${mo(e)}. It must be a hex colour such as "#3b6cff"`);let o=e.length===4?[...e.slice(1)].map(a=>a+a).join(""):e.slice(1),n=a=>parseInt(o.slice(a,a+2),16)/255;return[n(0),n(2),n(4)]}var Wa=(e,t,o)=>[e[0]+(t[0]-e[0])*o,e[1]+(t[1]-e[1])*o,e[2]+(t[2]-e[2])*o];function Mt(e,t){let o=Math.min(1,Math.max(0,t))*(e.length-1),n=Math.floor(o);return Wa(e[n],e[Math.min(e.length-1,n+1)],o-n)}function qa(e){if(e===void 0)return me;if(e===null||typeof e!="object"||Array.isArray(e))throw new Error("visi: colours must be an object with any of turn, tint and feelings");for(let s of Object.keys(e))if(!ns.includes(s))throw new Error(`visi: colours has no part named "${s}". Its parts are turn, tint and feelings`);let{turn:t,tint:o,feelings:n}=e;if(t!==void 0&&!(typeof t=="number"&&Number.isFinite(t)))throw new Error(`visi: colours.turn is ${mo(t)}. It must be a number of degrees`);let a=o===void 0?null:Ha(o,"colours.tint");if(n!==void 0&&(n===null||typeof n!="object"||Array.isArray(n)))throw new Error("visi: colours.feelings must be an object of feelings, each with a list of hex colours");let r={};for(let[s,h]of Object.entries(n!=null?n:{})){if(!D.includes(s))throw new Error(`visi: colours.feelings has no feeling named "${s}". The feelings are ${D.join(", ")}`);if(!Array.isArray(h))throw new Error(`visi: colours.feelings.${s} is ${mo(h)}. It must be a list of two or more hex colours`);if(h.length<2)throw new Error(`visi: colours.feelings.${s} has ${h.length===1?"1 colour":"no colours"}. It needs two or more`);r[s]=h.map((i,c)=>Ha(i,`colours.feelings.${s}[${c}]`))}let l=s=>{let h=[];for(let i=0;i<s.length;i+=3){let c=[s[i],s[i+1],s[i+2]];t!==void 0&&(c=Ht(c,t)),a&&(c=Wa(c,a,os)),h.push(...c)}return h},u={};for(let s of D){let h=r[s],i=me[s];if(!h&&t===void 0&&!a){u[s]=i;continue}let c=h?ke.flatMap((p,d)=>Mt(h,po*d/(ke.length-1))):i.ramp,b=h?Z(Mt(h,po),Mt(h,(1+po)/2),Mt(h,1)):i.body;u[s]=S(w({},i),{ramp:l(c),body:l(b)})}return u}var rs=3,ss=2,is=["size","speed","side","lead"],Ya=new WeakMap,Ga=e=>Ya.get(e),kt=e=>Math.min(1,Math.max(0,e));function bo(e,t){var r,l,u,s;if(e.figure!==void 0&&!(e.figure in he))throw new Error(`visi: no figure named "${e.figure}"`);let o=e.figure===void 0?void 0:he[e.figure],n=(l=(r=e.head)!=null?r:o==null?void 0:o.head)!=null?l:t==null?void 0:t.head,a=(s=(u=e.body)!=null?u:o==null?void 0:o.body)!=null?s:t==null?void 0:t.body;if(n===void 0||a===void 0)throw new Error("visi: createVisi needs a figure, or a head and a body");if(!(n in ie))throw new Error(`visi: no head named "${n}"`);if(!(a in ze))throw new Error(`visi: no body named "${a}"`);if(!De(n,a))throw new Error(`visi: ${Ua(n,a)}`);return{head:n,body:a}}var Ua=(e,t)=>`the ${e} head cannot sit on the ${t} body: its neck is too wide to end inside that head`,Ve=(e,t)=>typeof t=="string"&&Object.prototype.hasOwnProperty.call(e,t),X=e=>typeof e=="string"?`"${e}"`:String(e),ls=["feeling","hold","activity","spikiness","figure","head","body","restingMood","form"];function $a(e,t){if(e===null||typeof e!="object"||Array.isArray(e))throw new Error(`visi: ${t} must be an object`);let o=d=>new Error(`visi: in ${t}, ${d}`),n=e;for(let d of Object.keys(n))if(!ls.includes(d))throw o(`there is no part named "${d}"`);let a=(d,y)=>{if(typeof y=="string"){if(!Ve(K,y))throw o(`no feeling named "${y}"`);return}let g=y;if(!(g!==null&&typeof g=="object"&&[g.pleasure,g.arousal,g.dominance].every(m=>typeof m=="number"&&Number.isFinite(m))))throw o(`${d} must be a feeling's name or a point in pleasure, arousal and dominance`);if(g.until!==void 0&&g.until!==null&&!(typeof g.until=="number"&&Number.isFinite(g.until)))throw o(`${d}.until is ${X(g.until)}. It must be a time in milliseconds or null`)};n.feeling!==void 0&&n.feeling!==null&&a("feeling",n.feeling),n.restingMood!==void 0&&a("restingMood",n.restingMood);let{hold:r,activity:l,spikiness:u,form:s,figure:h,head:i,body:c}=n;if(r!==void 0){if(!(typeof r=="number"&&Number.isFinite(r)&&r>=0))throw o(`hold is ${X(r)}. It must be a number of seconds, 0 or more`);if(n.feeling===void 0||n.feeling===null)throw o("hold needs a feeling to hold")}if(l!==void 0&&!Ut.includes(l))throw o(`no activity named ${X(l)}`);if(u!==void 0&&!(typeof u=="number"&&Number.isFinite(u)))throw o(`spikiness is ${X(u)}. It must be a number`);if(s!==void 0&&s!=="figure"&&s!=="ball")throw o(`no form named ${X(s)}`);if(h!==void 0&&!Ve(he,h))throw o(`no figure named ${X(h)}`);if(i!==void 0&&!Ve(ie,i))throw o(`no head named ${X(i)}`);if(c!==void 0&&!Ve(ze,c))throw o(`no body named ${X(c)}`);let b=h===void 0?void 0:he[h],p={head:i!=null?i:b==null?void 0:b.head,body:c!=null?c:b==null?void 0:b.body};if(p.head!==void 0&&p.body!==void 0&&!De(p.head,p.body))throw o(Ua(p.head,p.body))}function us(e){return je(e!=null?e:"neutral")}function Xa(e){var y,g,v;let t=bo(e!=null?e:{}),o=(y=e.ballWhileWorking)!=null?y:!0,n=qa(e.colours),a={};if(e.presets!==void 0){if(e.presets===null||typeof e.presets!="object"||Array.isArray(e.presets))throw new Error("visi: presets must be an object of presets by name");for(let[m,f]of Object.entries(e.presets))$a(f,`preset "${m}"`),a[m]=w({},f)}let r={head:t.head,body:t.body,restingMood:us(e==null?void 0:e.restingMood),feeling:null,activity:"idle",form:"figure",spikiness:kt((g=e.spikiness)!=null?g:rn)},l=new Set,u=null,s={voice:null,over:U.over,settleAt:null,turn:0,asked:new Set},h=(m,f=U.over,M=!1)=>{m.activity!==void 0&&m.activity!==r.activity&&(s.voice=null,s.turn++),(m.feeling!==void 0||m.restingMood!==void 0&&r.feeling===null)&&(s.over=f,s.settleAt=M&&m.feeling?Date.now()+f*1e3:null),r=w(w({},r),m);for(let x of l)x()},i=null,c=m=>(i&&clearTimeout(i),i=null,o?m==="working"?(r.form!=="ball"&&(i=setTimeout(()=>{i=null,h({form:"ball"})},bn*1e3)),{activity:m}):{activity:m,form:r.activity==="working"?"figure":r.form}:{activity:m}),b=m=>{m!==r.activity&&h(c(m))},p=(m,f)=>(u&&clearTimeout(u),u=null,m===null?{feeling:null}:(f!==null&&(u=setTimeout(()=>{u=null,h({feeling:null})},Math.max(0,f-Date.now()))),{feeling:S(w({},je(m)),{until:f})})),d={get state(){return r},subscribe(m){return l.add(m),()=>{l.delete(m)}},feel(m,f){let{hold:M,over:x,settleMotion:T}=f!=null?f:{};if(x!==void 0&&!(typeof x=="number"&&Number.isFinite(x)))throw new Error(`visi: in feel(), over is ${X(x)}. It must be a number of seconds`);if(T!==void 0&&typeof T!="boolean")throw new Error("visi: in feel(), settleMotion must be true or false");let F=x===void 0?U.over:Math.min(U.most,Math.max(U.least,x));h(p(m,M===void 0?null:Date.now()+M*1e3),F,T)},setRestingMood(m){h({restingMood:je(m)})},idle:()=>b("idle"),listen:()=>b("listening"),think:()=>b("thinking"),speak:()=>b("speaking"),work:()=>b("working"),accent(m,f){if(m!==void 0&&!se.includes(m))throw new Error(`visi: no accent named ${X(m)}. The accents are ${se.join(", ")}`);let M=k=>new Error(`visi: in accent(), ${k}`);if(f!==void 0&&(f===null||typeof f!="object"||Array.isArray(f)))throw M("the settings must be an object with any of size, speed, side and lead");let x=f!=null?f:{};for(let k of Object.keys(x))if(!is.includes(k))throw M(`there is no setting named "${k}". The settings are size, speed, side and lead`);let{size:T,speed:F,side:P,lead:H}=x;if(T!==void 0&&!(typeof T=="number"&&Number.isFinite(T)&&T>=0))throw M(`size is ${X(T)}. It must be a number, 0 or more`);if(F!==void 0&&!(typeof F=="number"&&Number.isFinite(F)&&F>0))throw M(`speed is ${X(F)}. It must be a number above 0`);if(P!==void 0&&P!=="left"&&P!=="right")throw M(`side is ${X(P)}. It must be "left" or "right"`);if(H!==void 0&&!(typeof H=="number"&&Number.isFinite(H)&&H>=0))throw M(`lead is ${X(H)}. It must be a number of seconds, 0 or more`);if(r.form!=="figure"||!ht(r.activity,m))return;let B={which:m!=null?m:"any",options:{}};T!==void 0&&(B.options.size=Math.min(rs,T)),F!==void 0&&(B.options.speed=F),P!==void 0&&(B.options.side=P==="left"?-1:1),H!==void 0&&(B.lead=Math.min(ss,H));for(let k of s.asked)k(B)},voice(m){if(m!==null&&!(typeof m=="number"&&Number.isFinite(m)))throw new Error(`visi: voice() was given ${X(m)}. It takes a number from 0 to 1, or null`);s.voice=m===null?null:kt(m)},form(m){i&&clearTimeout(i),i=null,h({form:m})},character(m){let{head:f,body:M}=bo(m,r);h({head:f,body:M})},setSpikiness(m){h({spikiness:kt(m)})},load(m){var x;let f;if(typeof m=="string"){if(!Ve(a,m))throw new Error(`visi: no preset named "${m}"`);f=a[m]}else $a(m,"load()"),f=m;let M=bo(f,r);if(f.restingMood!==void 0&&(M.restingMood=je(f.restingMood)),f.spikiness!==void 0&&(M.spikiness=kt(f.spikiness)),f.feeling!==void 0){let T=f.feeling!==null&&typeof f.feeling=="object"&&"until"in f.feeling&&(x=f.feeling.until)!=null?x:null,F=f.hold!==void 0?Date.now()+f.hold*1e3:T;Object.assign(M,p(F!==null&&F<=Date.now()&&f.hold===void 0?null:f.feeling,F))}f.form!==void 0?(i&&clearTimeout(i),i=null,M.form=f.form,f.activity!==void 0&&(M.activity=f.activity)):f.activity!==void 0&&f.activity!==r.activity&&Object.assign(M,c(f.activity)),h(M)}};return Ya.set(d,{followPointer:(v=e.followPointer)!=null?v:!0,feelings:n,live:s}),d}var yo={notice:9,bore:.9,rest:.45,lead:.07,focusRate:22,eyes:{hz:5,damping:.95},head:{hz:2.4,damping:.9,gain:1},body:{hz:1.3,damping:.95,gain:.45},tilt:.1,blinkGap:[1.4,3.6],leanIn:.35};var hs=(e,t)=>e.pleasure===t.pleasure&&e.arousal===t.arousal&&e.dominance===t.dominance,Va=e=>e*e*(3-2*e),go=e=>Math.min(1,Math.max(0,e));function cs(e,t,o,n){var l;if(!(e!=null&&e.isConnected)||((l=e.checkVisibility)==null?void 0:l.call(e,{checkVisibilityCSS:!0,checkOpacity:!0}))===!1)return null;let a=e.getBoundingClientRect(),r=t.getBoundingClientRect();return!a.width||!a.height||!r.width||!r.height?null:Oa({x:(a.left+a.width/2-r.left)*o.width/r.width,y:(a.top+a.height/2-r.top)*o.height/r.height},o,n)}function ja(e,t){if(t==null)return e;let o=Date.now()-t;if(o<=0)return e;let n=1-.92*Va(go(o/2e3));return S(w({},e),{bounce:e.bounce*n,tremble:e.tremble*n,dart:e.dart*n})}function Ka(e,t,o={}){var Eo,Fo,zo;let n=e.getContext("webgl",{antialias:!1,premultipliedAlpha:!0});if(!n)throw new Error("visi: WebGL is not available");let a=Ra(n),r=Ga(t),l=(Eo=r==null?void 0:r.followPointer)!=null?Eo:!0,u=(Fo=r==null?void 0:r.feelings)!=null?Fo:me;if(u.calm.ramp.length!==Oe*3||u.calm.body.length!==Ie*3)throw new Error("visi: a feeling's colours do not match the shader");n.clearColor(0,0,0,0);let s=o,h=null,i=R=>{let Y=e.getBoundingClientRect();h={x:R.clientX-Y.left,y:R.clientY-Y.top}},c=()=>{h=null},b=R=>{R.pointerType!=="mouse"&&(h=null)};window.addEventListener("pointermove",i),window.addEventListener("pointerdown",i),window.addEventListener("pointerup",b),document.documentElement.addEventListener("pointerleave",c),window.addEventListener("blur",c);let p=kn(),d=[],y=[],g=r==null?void 0:r.live.turn,v=()=>{g!==(r==null?void 0:r.live.turn)&&(g=r==null?void 0:r.live.turn,d.length=0,y.length=0,dt(p))},m=R=>{v(),d.push(R)};r==null||r.live.asked.add(m);let f={head:t.state.head,body:t.state.body},M=uo(u,ie[f.head].feelings),x=no(f),T=x,F=x,P=1,H=new Uint8Array(512*3*4),B=ao(x,H);a.table("uOutline",0,B.width,B.height,B.bytes);let k=(zo=t.state.feeling)!=null?zo:t.state.restingMood,W=vt(k,Ge(me.calm),M),ee=Ge(ja(W,r==null?void 0:r.live.settleAt)),xe=w({},ft[t.state.activity]),E=Ge(W),L=Ge(E),ve=0,Ae=0,q=[],ae=[],le=new Array(Ie*4).fill(0),xo={x:0,y:0,swirl:0},We=On(),fe={x:0,y:0,swirl:0},vo=va(),Ao=new Array(ce*4).fill(0),Mo=new Array(ce*2).fill(0),I=fo(),ue=jn(),ko=At(0,yo.blinkGap),Tt=0,So=0,j=0,Za=R=>{var Vo,Ko,Jo,Zo,Qo;let Y=t.state,re=(Vo=s.still)!=null?Vo:!1,Ke=s.target,Et=s.framing==="face",J=w(w({},an),s.params);v();let Po=Y.activity==="speaking",Ro=Y.form==="figure"&&ue.amount<.02;if(re)_n(p),y.length=0;else{if(!Ro)dt(p),y.length=0;else if(Po||Y.activity==="listening"){zn(p,y,k,R);for(let $ of d){let ot=$.which==="any"?Sn(p):$.which;Fn(p,y,ot,k,$.lead,$.options)}}Nn(p,Po&&Ro?r?r.live.voice:null:0,ct(k).size),Yt(p,R)}d.length=0;let Lo=Gt(p),No=R*(1-Lo);re||(j+=No);let Re={width:e.clientWidth,height:e.clientHeight},Ft=Math.min(window.devicePixelRatio||1,2),Je=Math.round(Re.width*Ft),Ze=Math.round(Re.height*Ft);(e.width!==Je||e.height!==Ze)&&(e.width=Je,e.height=Ze,n.viewport(0,0,Je,Ze)),(Y.head!==f.head||Y.body!==f.body)&&(f={head:Y.head,body:Y.body},T=x,F=no(f),P=0,M=uo(u,ie[f.head].feelings),vt(k,W,M)),P<1&&(P=re?1:Math.min(1,P+R/mn),x=P>=1?F:ba(T,F,Va(P)),B=ao(x,H),a.table("uOutline",0,B.width,B.height,B.bytes));let Le=yo,Bo=Ke&&"current"in Ke,_o=Et?0:Qt,Me=Bo?cs(Ke.current,e,Re,_o):Ke;if(re||Me&&!Bo){if(I=fo(),Me&&Number.isFinite(Me.x)&&Number.isFinite(Me.y)){let _=Math.min(1,Math.max(-1,Me.x)),$=Math.min(1,Math.max(-1,Me.y));I.focus={x:_,y:$},I.head={x:_,y:$},I.body={x:_*Le.body.gain,y:$*Le.body.gain}}}else{Ln(p)&&Da(ko,j,Le.blinkGap);let $=Ca(ko,j,Le.blinkGap)?[0,0]:[1,1];Ia(I,l?_a(h,Re,_o):null,Le,$,fn,R,Me)}let Oo=x.turn*Math.PI/180,Io=Cn(p,I.head.x),Qa=Io*Oo,Do=(Ko=r==null?void 0:r.live.over)!=null?Ko:U.over,qe=(Jo=Y.feeling)!=null?Jo:Y.restingMood;if(!hs(qe,k)){let _=Math.hypot(qe.pleasure-k.pleasure,qe.arousal-k.arousal,qe.dominance-k.dominance);k=qe,vt(k,W,M),re||(Ae+=at.kick*W.pop*Math.min(1,_/cn)*Math.min(1,dn/Do))}let Co=ft[Y.activity],Ho=ja(W,r==null?void 0:r.live.settleAt);if(re)xn(ee,Ho),vn(xe,Co),ve=0,Ae=0;else{wn(ee,Ho,R,Do),Wt(xe,Co,R,U.over);let _=2*Math.PI*at.hz,$=Math.max(1,Math.ceil(R*120));for(let ot=0;ot<$;ot++)Ae+=(-_*_*ve-2*at.damping*_*Ae)*(R/$),ve+=Ae*(R/$)}Gn(ee,xe,E),re||Qn(xo,E,J.flow,p,No),Wn(E,p,L),In(p,We),ea(xo,We,fe);let zt=E.bounce*Math.abs(Math.sin(j*5.2)),er=E.tremble*Math.sin(j*41)*(.6+.4*Math.sin(j*7.3)),Wo=E.dart*Math.tanh(5*Math.sin(j*2.3))*(.75+.25*Math.sin(j*.9)),qo=Math.exp(.16*ve+.05*zt);a.set("uRes",Je,Ze),a.set("uRange",B.headRange,B.bodyRange),a.set("uHead",x.wide,x.half,x.pivot,x.depth),a.set("uDrift",x.drift*x.wide),a.set("uBody",x.top,x.base,x.neck,x.widest);let $o=[Qa,I.head.y*Oo*.6-L.nod,I.tilt+L.roll];a.set("uTurn",...$o),a.set("uOpen",I.openLeft,I.openRight);let Yo=(I.gaze.x+L.gazeX+Wo)*It.x*x.wide,tr=(I.gaze.y+L.gazeY+.3*Wo)*It.y*x.half;a.set("uGaze",Yo,tr),a.set("uSway",I.body.x*un+Hn(p)),a.set("uReach",Io*Dt.x+.0035*er,I.head.y*Dt.y+L.lift+.016*zt+.02*ve),a.set("uZoom",1+hn*Le.leanIn*I.interest+L.lean);let te=x.eyes,or=L.eyeSize*L.eyeWide*(1+Math.max(L.uneven,0));a.set("uEye",te.x,te.y,te.halfWide,te.halfTall),a.set("uPill",te.pill),a.set("uEyeSize",L.eyeSize*Math.min(1,wa(x,Math.abs(Yo))/Math.max(or,.001))),a.set("uEyeForm",L.eyeWide,L.eyeTall,(te.swing*L.eyeTilt-te.tilt)*Math.PI/180,L.uneven),a.set("uLids",L.lidTop,L.lidTopLean,L.lidBottom,L.lidBottomLean);let $e=go(Y.spikiness),Go=Math.min(1,$e/sn);a.set("uFur",pn*J.fur*E.fur*$e*We.fur),a.set("uShow",Go,Go),a.set("uRag",E.furRag);let Pt=E.headWide/Math.sqrt(qo),Rt=E.headTall*qo;a.set("uWide",Pt,E.shoulders),a.set("uChin",go((J.chin+E.chin-Bt)/(1-Bt))),a.set("uTall",Rt),a.set("uSag",L.sag-.012*zt),a.set("uFlowed",fe.x,fe.y,fe.swirl);let Uo=Math.hypot(E.flowX,E.flowY)||1;a.set("uFlow",E.flowX/Uo,E.flowY/Uo,E.swirl),a.setList("uRamp",3,qt(E.ramp,j,Be.swing,q,E.hue)),a.setList("uPatchColor",3,qt(E.body,j+40,Be.swing,ae,E.hue));let nr=Math.sqrt(Math.min(1.2,x.widest/ln));for(let _=0;_<Se.length;_++){let $=Se[_];le[_*4]=$.x*x.widest+Be.wander*Math.sin(fe.x*1.3+fe.swirl*.8+_*2.1),le[_*4+1]=x.top-$.depth+Be.wander*Math.sin(fe.y*1.3+fe.swirl*.8+_*1.7+1.57),le[_*4+2]=$.radius*nr}a.setList("uPatch",4,le),a.set("uSlide",Be.slide),a.set("uGlow",J.glow*E.glow),a.set("uSoft",J.soft),a.set("uBreath",Math.sin(j*1.3));let ar=Math.hypot(I.headSpeed.x,I.headSpeed.y),Qe=ta(E,J.waveLength,J.spikeSize),Xo=Qe.length;Zn(ue,Y.form==="ball",null,re,I.interest,ar,E.furPace*(1-Lo),Xo,E.furUp,E.furOften,R,J.spins>0?1/J.spins:0,Qe.rag,Qe.gap),re||oa(p,ue,E,Qe,R);let pe=z.radius*J.ballSize,[et,tt]=ue.waves;a.set("uBall",ue.amount),Ta(vo,W,j,x,Pt,Rt,Math.min(1,$e/nt),re,R);let Lt=Math.min(1,Math.max(0,ue.amount/.3)),jo=Ea(vo,x,$o,Pt,Rt,1-Lt*Lt*(3-2*Lt),Ao,Mo),Ne=Et?na(Re,x,{amount:ue.amount,radius:pe,feel:E,spikiness:$e}):null;a.set("uFace",Et?1:0),a.set("uUnit",((Zo=Ne==null?void 0:Ne.unit)!=null?Zo:co(Re))*Ft),a.set("uLift",(Qo=Ne==null?void 0:Ne.lift)!=null?Qo:Qt),a.setList("uBlob",4,Ao),a.setList("uBlobFat",2,Mo),a.set("uBlobs",jo<0?0:1,.003+.02*Math.max(jo,0)),a.set("uSpin",ue.turned*J.spins*2*Math.PI),a.set("uBallR",pe);let Nt=Math.min(1,z.eyeReach*pe/(te.x+te.halfWide),z.eyeReach*pe/(z.eyeRise*pe+te.halfTall)),rr=Math.min(z.eyeRise*pe,Math.max(-z.eyeRise*pe,te.y*Nt));a.set("uBallEye",Nt,rr/Nt),a.set("uWobble",ue.wobble),a.set("uClock",j),a.set("uWaveA",et.x,et.y,et.z,Kt(et,We)),a.set("uWaveB",tt.x,tt.y,tt.z,Kt(tt,We)),a.set("uSpike",z.spikeGap*J.spikeSize*E.furFine,pe*z.spikeHeight*$e*(.8+.2*I.interest)*(.6+.4*Math.min(E.fur,1.5)),Xo),n.clear(n.COLOR_BUFFER_BIT),n.drawArrays(n.TRIANGLES,0,3)},To=R=>{let Y=Math.min((R-(So||R))/1e3,.1);So=R,Za(Y),Tt=requestAnimationFrame(To)};return Tt=requestAnimationFrame(To),{update(R){s=R},destroy(){cancelAnimationFrame(Tt),r==null||r.live.asked.delete(m),window.removeEventListener("pointermove",i),window.removeEventListener("pointerdown",i),window.removeEventListener("pointerup",b),document.documentElement.removeEventListener("pointerleave",c),window.removeEventListener("blur",c)}}}var ds={calm:"at rest",warm:"fond or friendly",curious:"interested and wanting to know more",unsure:"doubtful or hesitant",delighted:"very pleased",startled:"caught by a sudden surprise",angry:"cross or frustrated",deflated:"let down or sorry",docile:"meek and willing",disdainful:"cool and unimpressed",neutral:"plain, with no feeling in particular"},fs={"up-nod":"a lift of the head, bright or asking","hard-nod":"a firm nod on the word that matters most","soft-nod":"a gentle nod, agreeing or thoughtful","small-beat":"a small nod on a lesser stress","eye-lead":"the eyes drop and the head follows, a new thought","body-lift":"a breath in before an excited word",reverse:"a lean to one side, a change of mind",gap:"a short stop before the most important word",hold:"stillness after a line that matters",take:"a start of surprise",shake:"a shake of the head, no or not at all",tilt:"a tilt of the head, a question, doubt or fondness","look-away":"a look away while thinking",glance:"a glance to one side, this one or that one","lean-in":"a lean towards the user, interest or care"},wo={pleasure:"How pleasant the feeling is, from -1 (unhappy) to 1 (happy).",arousal:"How stirred up it is, from -1 (still and slow) to 1 (alert and excited).",dominance:"How in command it is, from -1 (yielding, overwhelmed) to 1 (sure, in control)."},ps=["pleasure","arousal","dominance"],St={least:.3,most:60};function Ja(e){let t=D.map(u=>`${u} (${ds[u]}) at ${K[u].pleasure}, ${K[u].arousal}, ${K[u].dominance}`).join("; "),o='"pleasure", "arousal" and "dominance" must each be a number from -1 to 1.',n=[...se],a=`While listening, choose from ${ut.join(", ")}.`,r=n.map(u=>`${u} (${fs[u]})`).join(", "),l=u=>n.includes(u);return{name:"express",description:`Shows how you feel on your face in the interface, and a gesture with it if you give one. The user sees it at once. Call it when your feeling changes. Keep writing your reply as usual. You give the feeling as three numbers, each from -1 to 1: pleasure, arousal and dominance, in that order. These feelings sit at these points, and a point between them shows a blend: ${t}.`,schema:{type:"object",properties:{pleasure:{type:"number",description:wo.pleasure},arousal:{type:"number",description:wo.arousal},dominance:{type:"number",description:wo.dominance},hold:{type:"number",description:`Seconds to show it before the face returns to its resting mood, from ${St.least} to ${St.most}. Leave it out to keep the feeling until the next call.`},gesture:{type:"string",enum:n,description:`One small movement made now. While speaking, choose any gesture. ${a} Leave it out in other activities, in ball form or for no gesture. The gestures are ${r}.`}},required:["pleasure","arousal","dominance"],additionalProperties:!1},run(u){let s=u;if(typeof s=="string")try{s=JSON.parse(s)}catch(v){s=null}let h=s&&typeof s=="object"?s:{},i=ps.map(v=>typeof h[v]=="string"&&h[v].trim()!==""?Number(h[v]):h[v]);if(!i.every(v=>typeof v=="number"&&Number.isFinite(v)))return`No feeling was shown. ${o}`;let c=lo({pleasure:i[0],arousal:i[1],dominance:i[2]}),b=typeof h.hold=="string"?Number(h.hold):h.hold,p=typeof b=="number"&&Number.isFinite(b)?Math.min(St.most,Math.max(St.least,b)):void 0;try{e.feel(c,p===void 0?void 0:{hold:p})}catch(v){return"No feeling was shown. The face could not be changed."}let d=`pleasure ${c.pleasure}, arousal ${c.arousal}, dominance ${c.dominance}, nearest to ${La(c)}`,y=p===void 0?`Showing ${d}.`:`Showing ${d}, for ${p} seconds.`;if(h.gesture===void 0||h.gesture===null||h.gesture==="")return y;let g=typeof h.gesture=="string"?h.gesture.trim().toLowerCase().replace(/[\s_]+/g,"-"):h.gesture;if(!l(g)){let v=e.state.activity==="listening"?ut:n;return`${y} No gesture was made. "gesture" must be one of ${v.join(", ")}.`}if(e.state.form!=="figure")return`${y} No gesture was made. The ball cannot gesture.`;if(!ht(e.state.activity,g)){let v=e.state.activity==="listening"?a:"Gestures show only while speaking or listening.";return`${y} No gesture was made. ${v}`}try{e.accent(g)}catch(v){return`${y} No gesture was made.`}return`${y} Made the gesture ${g}.`}}}window.VisiCore={mount:Ka,createVisi:Xa,expressTool:Ja,ACCENT_NAMES:se,FEELING_NAMES:D,FIGURE_NAMES:eo,HEAD_NAMES:mt,BODY_NAMES:bt,PAD_POINTS:K,allowed:De,version:"0.2.0"};})();
