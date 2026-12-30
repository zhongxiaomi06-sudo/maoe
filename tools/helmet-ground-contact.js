// One downward query for an already validated, indexed terrain. The nearest
// original face is reported even when it is double-sided and points downward.
((lib,group,arg)=>{
  'use strict'
  let fault='GROUND_RUNTIME'
  function check(ok,code){
    if(!ok){fault=code;throw Error(code)}
  }
  try{
    const {Vector3,Matrix3,Raycaster,Mesh,Group}=lib
    const finite=Number.isFinite,int=Number.isSafeInteger
    const vector=p=>p instanceof Vector3&&finite(p.x)&&finite(p.y)&&finite(p.z)
    const near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<=1e-8+1e-12*Math.max(Math.abs(a),Math.abs(b))
    const same=(p,q)=>near(p.x,q.x)&&near(p.y,q.y)&&near(p.z,q.z)
    check(group instanceof Group&&group.visible===true&&Array.isArray(group.children)&&
      group.children.length<=4096&&vector(arg),'GROUND_INPUT')
    const origin=new Vector3(arg.x,arg.y,arg.z)
    const cast=new Raycaster(origin,new Vector3(0,-1,0))
    cast.layers.enableAll()
    group.updateWorldMatrix(true,false,true)

    // Three r187 appends each intersection to the optional target. Retain only
    // its nearest entry, even when a mesh has many coincident triangles.
    const hits=[]
    let current
    hits.push=h=>{
      check(h.object===current&&finite(h.distance)&&h.distance>=0&&vector(h.point),'GROUND_HIT')
      if(!hits.length||h.distance<hits[0].distance)hits[0]=h
      return hits.length
    }
    for(const obj of group.children){
      if(!(obj instanceof Mesh)||!obj.visible||!obj.material?.visible)continue
      const g=obj.geometry
      // Mesh.raycast computes and stores a missing sphere. Fail before it
      // could mutate the input. The existing terrain guard also requires this.
      check(obj.parent===group&&Object.getPrototypeOf(obj)===Mesh.prototype&&
        obj.raycast===Mesh.prototype.raycast&&obj.getVertexPosition===Mesh.prototype.getVertexPosition&&
        obj._computeIntersections===Mesh.prototype._computeIntersections&&
        g?.isBufferGeometry===true&&vector(g.boundingSphere?.center)&&
        finite(g.boundingSphere.radius)&&g.boundingSphere.radius>0&&
        [0,1,2].includes(obj.material.side),'GROUND_MESH')
      const index=g.index,position=g.attributes.position
      const start=g.drawRange.start,count=g.drawRange.count
      check(position?.itemSize===3&&int(position.count)&&position.count>=3&&position.count<=500000&&
        index?.itemSize===1&&int(index.count)&&index.count>=3&&index.count<=3000000&&
        index.count%3===0&&int(start)&&start>=0&&start%3===0&&
        (count===Infinity||int(count)&&count>=0&&count%3===0),'GROUND_INDEX')
      obj.updateWorldMatrix(false,false,true)
      const matrix=obj.matrixWorld,det=matrix.determinant()
      check(matrix.elements.every(finite)&&finite(det)&&det!==0&&
        matrix.elements[3]===0&&matrix.elements[7]===0&&matrix.elements[11]===0&&
        matrix.elements[15]===1,'GROUND_MATRIX')
      current=obj
      check(cast.intersectObject(obj,false,hits)===hits,'GROUND_HIT')
    }
    if(!hits.length)return {hit:false,above:false,upward:false,consistent:false}

    const {object,face,faceIndex,point,distance,barycoord:bary,normal}=hits[0]
    const {index,attributes,drawRange}=object.geometry
    const offset=3*faceIndex
    check(int(faceIndex)&&offset>=drawRange.start&&offset+2<index.count&&
      offset+2<drawRange.start+drawRange.count&&face,'GROUND_INDEX')
    const [a,b,c]=[face.a,face.b,face.c].map((v,i)=>{
      check(int(v)&&v>=0&&v<attributes.position.count&&index.getX(offset+i)===v,'GROUND_INDEX')
      const p=new Vector3().fromBufferAttribute(attributes.position,v)
      check(vector(p),'GROUND_POINT')
      return p
    })
    // Check the winding itself. Three flips its interpolated normal toward
    // the ray on a back-face hit, which would give a false upward reading.
    const matrix=object.matrixWorld
    const n=b.clone().sub(a).cross(c.clone().sub(a))
    check(vector(n)&&finite(n.lengthSq())&&n.lengthSq()>0&&vector(face.normal)&&
      same(n.normalize(),face.normal)&&(!attributes.normal||vector(normal)),'GROUND_NORMAL')
    n.applyNormalMatrix(new Matrix3().getNormalMatrix(matrix))
    const side=object.material.side // Pinned Three r187 front, back, double.
    check(vector(n)&&near(n.lengthSq(),1)&&n.y!==0&&(side===2||(side===0?n.y>0:n.y<0)),
      'GROUND_NORMAL')
    check(vector(bary)&&near(bary.x+bary.y+bary.z,1)&&
      Math.min(bary.x,bary.y,bary.z)>=-1e-8&&Math.max(bary.x,bary.y,bary.z)<=1+1e-8,
      'GROUND_POINT')
    const local=new Vector3().addScaledVector(a,bary.x).addScaledVector(b,bary.y)
      .addScaledVector(c,bary.z)
    const projected=local.clone().applyMatrix4(matrix)
    const expected=new Vector3(origin.x,origin.y-distance,origin.z)
    check(vector(local)&&vector(projected)&&same(projected,point)&&same(expected,point)&&
      near(point.distanceTo(origin),distance),'GROUND_POINT')
    return {hit:true,above:distance>0,upward:n.y>0,consistent:true}
  }catch{throw Error(fault)}
})
