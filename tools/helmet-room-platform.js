(function(THREE,GLTFLoader,canvas,ratio){
  'use strict'
  const check=(ok,code)=>{if(!ok)throw Error('ROOM_PLATFORM_'+code)}
  const connected=()=>canvas instanceof HTMLCanvasElement&&canvas.ownerDocument===document&&
    canvas.isConnected
  check(THREE?.REVISION==='180'&&typeof THREE.WebGLRenderer==='function'&&
    typeof GLTFLoader==='function','LIBRARY')
  check(connected(),'CANVAS')
  check(Number.isFinite(ratio)&&ratio>0&&ratio<=4,'RATIO')

  let closed=false,started=false,release=null
  class WebGLRenderer extends THREE.WebGLRenderer {
    constructor(options={}){
      check(!closed&&!started,'LIFETIME')
      check(options!==null&&typeof options==='object'&&!Array.isArray(options),'OPTIONS')
      const {canvas:target=canvas,context=null,...rest}=options
      check(target===canvas&&connected(),'CANVAS')
      check(context===null||context instanceof WebGL2RenderingContext&&
        context.canvas===canvas&&canvas.getContext('webgl2')===context,'CONTEXT')
      // Getters on the options may have disposed the scope or claimed its one renderer.
      check(!closed&&!started,'LIFETIME')
      started=true
      super({...rest,canvas,context})

      // The application may dispose first. Keep context loss owned by the scope.
      const stop=this.setAnimationLoop.bind(this),lose=this.forceContextLoss.bind(this)
      const original=this.dispose.bind(this)
      let disposed=false
      const disposeOnce=()=>{
        if(disposed)return
        disposed=true
        original()
      }
      this.dispose=disposeOnce
      const cleanup=()=>{
        try{stop(null)}finally{
          try{disposeOnce()}finally{lose()}
        }
      }
      if(closed||!connected()||this.domElement!==canvas||this.getContext().canvas!==canvas){
        cleanup()
        throw Error('ROOM_PLATFORM_CANVAS')
      }
      release=cleanup
    }
  }
  function dispose(){
    if(closed)return
    closed=true
    const cleanup=release
    release=null
    if(cleanup)cleanup()
  }

  const {Scene,Color,PerspectiveCamera,AmbientLight,DirectionalLight,Group,BoxGeometry,
    MeshStandardMaterial,Mesh,SphereGeometry,MeshBasicMaterial,TextureLoader,RepeatWrapping,
    PlaneGeometry,CylinderGeometry,CapsuleGeometry,Box3,Vector3,AnimationMixer,Raycaster,
    Vector2,Plane}=THREE
  const scope={Scene,Color,PerspectiveCamera,WebGLRenderer,pixelRatio:ratio,AmbientLight,
    DirectionalLight,Group,BoxGeometry,MeshStandardMaterial,Mesh,SphereGeometry,
    MeshBasicMaterial,TextureLoader,RepeatWrapping,PlaneGeometry,CylinderGeometry,
    CapsuleGeometry,GLTFLoader,Box3,Vector3,AnimationMixer,Raycaster,Vector2,Plane,dispose}
  check(RepeatWrapping===1000&&Object.keys(scope).every(k=>
    k==='pixelRatio'||k==='RepeatWrapping'||typeof scope[k]==='function'),'LIBRARY')
  return Object.freeze(scope)
})
