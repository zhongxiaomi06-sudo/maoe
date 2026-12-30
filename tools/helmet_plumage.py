"""Small retained meshes for a spherical bird. No frame loop or new input target."""

SCRIPT = r""";(()=>{
  "use strict";
  const cache=new WeakMap();
  function build(N,keep){
    const geometry=keep(new N.SphereGeometry(1,16,12));
    function tint(color,emissive,roughness=.86){
      return keep(new N.MeshStandardMaterial({color,emissive,roughness}));
    }
    return {geometry,eye:tint(0x251933,0x110c16,.22),light:tint(0xffffff,0xeefaff),
      cheek:tint(0xf58e73,0xc74e45),wing:tint(0xacc8dc,0x547699),
      tip:tint(0xfff5df,0xb7a68c),foot:tint(0xe69544,0xbd6622),
      fluff:tint(0xf7ead3,0xb99c80),count:0};
  }
  function paint(N,body,retain){
    if(!cache.has(retain))cache.set(retain,build(N,retain));
    const m=cache.get(retain), tilt=(m.count++%3-1)*.17;
    function oval(mat,x,y,z,rx,ry,rz,a=0){
      const p=new N.Mesh(m.geometry,mat);
      p.position.set(x,y,z);
      p.scale.set(rx,ry,rz);
      p.rotation.z=a;
      p.raycast=()=>{};
      body.add(p);
    }
    // The existing bill, body and its scale animation stay in charge.
    // The cheeks and brow follow each bird's original breathing motion.
    oval(m.fluff,0,-.193,.357,.375,.29,.153);
    oval(m.foot,0,.047,.586,.091,.052,.066);
    oval(m.tip,-.045+tilt*.18,.51,.008,.065,.119,.057,.58+tilt);
    oval(m.fluff,.055,.498,.006,.05,.103,.051,-.41+tilt);
    for(const d of [-1,1]){
      oval(m.wing,d*.482,-.052,.081,.105,.231,.164,d*.33);
      oval(m.tip,d*.517,-.098,.209,.036,.083,.035,d*.31);
      oval(m.tip,d*.182,.126,.367,.211,.216,.129,-d*.24);
      oval(m.eye,d*.187,.126,.463,.073,.088,.05,-d*.06);
      oval(m.light,d*.187-.016,.156,.509,.024,.026,.013);
      oval(m.cheek,d*.288,-.007,.424,.073,.039,.032,d*.17);
      oval(m.foot,d*.181,-.457,.116,.11,.055,.135,-d*.07);
    }
  }
  if("MAOEPlumage" in globalThis)throw Error("DECOR_SCOPE");
  Object.defineProperty(globalThis,"MAOEPlumage",{value:paint});
})();
""".encode("ascii")
