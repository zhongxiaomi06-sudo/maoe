(async function(T,group,getContext,draw){
  'use strict'
  // Only the diagnostic scene sees vertex colors. Bind the same transferred
  // positions, normals and index; never edit the world or derive face normals.
  const owned=[],sources=[],check=ok=>{if(!ok)throw Error('LANDSCAPE_MESH')}
  const finite=Number.isFinite
  try{
    const view=new T.Group(),sun=new T.Vector3(-.63,.67,.39).normalize()
    const bySide=new Map()
    for(const source of group.children){
      if(!(source instanceof T.Mesh)||!source.visible||!source.material?.visible)continue
      const {geometry:g,material:m,matrixWorld:matrix}=source
      check(source.parent===group&&g instanceof T.BufferGeometry&&
        m.isMaterial===true&&!m.wireframe&&[0,1,2].includes(m.side))
      const {position,normal}=g.attributes,index=g.index
      check(position instanceof T.BufferAttribute&&normal instanceof T.BufferAttribute&&
        normal.itemSize===3&&normal.count===position.count&&normal.array instanceof Float32Array&&
        index instanceof T.BufferAttribute&&index.array instanceof Uint32Array)
      const det=matrix.determinant()
      check(matrix.elements.every(finite)&&finite(det)&&det!==0)
      const transform=new T.Matrix3().getNormalMatrix(matrix)
      check(transform.elements.every(finite))
      const colors=new Float32Array(3*normal.count),visited=new Uint8Array(normal.count)
      const n=new T.Vector3()
      for(let j=0;j<index.count;j++){
        const i=index.array[j]
        check(i<normal.count)
        if(visited[i])continue
        visited[i]=1
        n.fromBufferAttribute(normal,i).applyMatrix3(transform)
        const length=n.length()
        check(finite(length)&&length>0)
        n.divideScalar(length)
        check(Math.abs(n.lengthSq()-1)<1e-8)
        // A directional key and cool sky fill in linear RGB. No elevation,
        // random detail, mesh identity or screen coordinates affect the tint.
        const key=(.5+.5*n.dot(sun))**2,sky=.5+.5*n.y
        colors[3*i]=.017+.80*key+.07*sky+.04*(1-n.x)
        colors[3*i+1]=.05+.50*key+.28*sky+.05*(1+n.z)
        colors[3*i+2]=.105+.20*key+.29*sky+.048*(1+n.x)
      }
      const geometry=new T.BufferGeometry()
      owned.push(geometry)
      geometry.setIndex(index)
      geometry.setAttribute('position',position)
      geometry.setAttribute('normal',normal)
      geometry.setAttribute('color',new T.BufferAttribute(colors,3))
      geometry.setDrawRange(g.drawRange.start,g.drawRange.count)
      geometry.boundingBox=g.boundingBox.clone()
      geometry.boundingSphere=g.boundingSphere.clone()
      if(!bySide.has(m.side)){
        const material=new T.MeshBasicNodeMaterial()
        owned.push(material)
        material.vertexColors=true
        material.side=m.side
        bySide.set(m.side,material)
      }
      const mesh=new T.Mesh(geometry,bySide.get(m.side))
      mesh.renderOrder=source.renderOrder
      mesh.matrixAutoUpdate=false
      mesh.matrix.copy(matrix)
      mesh.matrixWorld.copy(matrix)
      view.add(mesh)
      sources.push({source,g,m,mesh,normal,position,index})
    }
    check(sources.length>0)
    const frames=await draw(T,view,getContext)
    for(const {source,g,m,mesh,normal,position,index} of sources){
      check(source.parent===group&&source.geometry===g&&source.material===m&&
        source.matrixWorld.equals(mesh.matrixWorld)&&g.attributes.normal===normal&&
        g.attributes.position===position&&g.index===index)
    }
    return frames
  }finally{
    for(const item of owned)item.dispose()
  }
})
