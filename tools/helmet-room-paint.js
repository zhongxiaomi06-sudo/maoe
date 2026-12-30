// The relief is a camera-facing pigment layer. It never creates a mesh,
// changes a raycast or assigns a new texture to the underlying material.
(function paint(index){
  'use strict'
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=320
  const g=canvas.getContext('2d',{alpha:true})
  g.scale(3.2,3.2)
  g.lineJoin=g.lineCap='round'
  const ink=['#642933','#582613','#173b46'][index],cream='#fff3ce'
  const ramp=(a,b,colors)=>{
    const grad=g.createLinearGradient(0,a,0,b)
    colors.forEach((value,i)=>grad.addColorStop(i/(colors.length-1),value))
    return grad
  }
  function paint(path,fill,stroke,width){
    if(fill){g.fillStyle=fill;g.fill(path)}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=width;g.stroke(path)}
  }
  const shape=(d,...style)=>paint(new Path2D(d),...style)
  function oval(x,y,rx,ry,...style){
    const p=new Path2D()
    p.ellipse(x,y,rx,ry,0,0,2*Math.PI)
    paint(p,...style)
  }
  function star(x,y,r){
    g.save()
    g.translate(x,y)
    g.scale(r,r)
    shape('M0 -1 Q.1 -.1 .8 0 Q.1 .1 0 1 Q-.1 .1 -.8 0 Q-.1 -.1 0 -1Z','#fffde2')
    g.restore()
  }
  const gold=ramp(10,90,['#fff7aa','#edaf47','#ffdc78','#995024','#f6be5a'])
  const shell=[
    ['#fff2cb','#ffbd83','#e77452'],['#ffef90','#ffc746','#eb8126'],
    ['#cdfff3','#60ddc4','#19999d']
  ][index]
  oval(50,50,47.7,47.7,ink)
  oval(50,50,45.5,45.5,gold)
  oval(50,50,41.9,41.9,ramp(10,90,shell),ink,1.9)
  shape('M15 42 C20 20 37 14 51 14',null,'#fff9ca',2.8)
  shape('M58 86 Q74 82 81 69',null,ink+'66',2.2)
  if(index===0){
    // Three layers of sponge and cream, a raspberry and a folded leaf.
    oval(52,72,27,5,'#81343e60')
    shape('M23 48 L72 38 L77 65 Q56 80 23 65 Z',ramp(40,73,
          ['#ffd37d','#cc5e31','#ec8a3c']),ink,4)
    shape('M24 54 Q53 66 75 53 L75 59 Q53 72 24 60Z','#fff2bd',ink,1.7)
    shape('M22 46 L52 30 Q72 31 77 42 L76 50 Q74 55 67 51 C65 62 58 63 55 54 '+
          'Q49 51 45 54 Q38 60 34 52 Q22 53 22 46Z',ramp(34,55,['#fffbdf','#ffd6b8']),ink,3.5)
    shape('M52 28 Q54 15 68 20 Q66 30 54 32Z','#527d41',ink,2.6)
    oval(47,33,10,10,ramp(24,42,['#ff7463','#d01e46']),ink,3.4)
    oval(44,29,3,2.5,'#fff4e6')
    shape('M28 46 Q52 51 70 43',null,'#f58586',2.7)
    star(72,31,5)
    star(32,32,4)
  }else if(index===1){
    // Raised key with a ruby in its open bow.
    g.save()
    g.translate(49,50)
    g.rotate(.72)
    const body='M-5 -7 L-5 29 Q-5 33 -1 33 L12 33 L12 24 L5 24 L5 21 L12 21 L12 13 L5 13 L5 -7 Z'
    shape(body,cream,ink,4.6)
    shape('M-1 0 V27 H7 M1 17 H7',null,'#d2811f',3)
    oval(0,-15,16,16,'#fff3af',ink,4.8)
    oval(0,-15,9,9,'#ed9625',ink,2.7)
    shape('M0 -23 L7 -15 L0 -7 L-7 -15Z','#b32235',ink,2.2)
    shape('M0 -21 L-5 -15 L0 -14Z','#ff9e83')
    shape('M-12 -18 Q-9 -26 -2 -27',null,'white',2.5)
    shape('M-7 3 H7',null,ink,4)
    g.restore()
    star(28,35,6)
    star(71,66,6)
  }else{
    // Glass vial, cork stopper, gold collar and two bright bubbles.
    g.save()
    g.translate(50,50)
    g.rotate(.18)
    g.translate(-50,-50)
    shape('M41 21 L59 21 L57 34 H43Z','#cb7542',ink,3.4)
    shape('M42 33 L42 41 C15 52 24 78 50 78 C76 78 85 52 58 41 L58 33Z',
          ramp(32,72,['#fdffee','#c6fff2']),ink,4.2)
    shape('M31 55 Q37 52 49 56 Q60 60 69 53 Q77 72 50 73 Q27 73 31 55Z',
          ramp(54,74,['#00b1bb','#075074']),ink,2)
    shape('M39 29 H61 Q64 33 61 36 H39 Q36 33 39 29Z',gold,ink,3)
    shape('M37 53 Q39 49 45 47',null,'white',3.4)
    oval(42,62,4,4,'#99ffee')
    oval(56,66,2.4,2.4,'#f6fff8')
    oval(56,48,2.8,2.8,'#20aabb')
    g.restore()
    star(30,32,6)
    star(73,45,4.8)
  }
  return canvas
})
