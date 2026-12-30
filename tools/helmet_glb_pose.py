"""Local Three.js r180 pose probe. Only counts cross the browser boundary."""

POSE = r"""
function checkPose(THREE, gltf, renderer) {
  let failure = 'GLB_POSE_RUNTIME';
  const requirePose = (ok, code) => {
    if (!ok) {
      failure = 'GLB_POSE_' + code;
      throw Error(failure);
    }
  };
  try {
    const root = gltf.scene, clips = gltf.animations, {json, associations} = gltf.parser;
    const gl = renderer.getContext(), flags = gl.getContextAttributes();
    requirePose(root.isObject3D && !root.parent && clips.length > 0 &&
      clips.length === json.animations.length, 'SCENE');
    requirePose(flags?.alpha && !flags.antialias && gl.drawingBufferWidth === 256 &&
      gl.drawingBufferHeight === 256 && renderer.getRenderTarget() === null, 'BUFFER');
    const nodes = new Map(), objects = [], meshes = [], skins = [], culling = new Map();
    const stats = {meshes:0, skinnedMeshes:0, joints:0, tracks:0, clips:clips.length,
      samples:0, movingClips:0, visibleClips:0, minPixels:65536, maxPixels:0};
    let vertices = 0;
    root.traverse(node => {
      objects.push(node);
      const index = associations.get(node)?.nodes;
      if (index !== undefined) {
        requirePose(!nodes.has(index) && json.nodes[index], 'NODE');
        nodes.set(index, node);
      }
      if (!node.isMesh) return;
      meshes.push(node);
      culling.set(node, node.frustumCulled);
      vertices += node.geometry.getAttribute('position').count;
      if (node.isSkinnedMesh) skins.push(node);
    });
    stats.meshes = meshes.length;
    stats.skinnedMeshes = skins.length;
    requirePose(vertices > 0 && vertices * clips.length <= 2000000, 'LIMIT');
    const matrix = m => requirePose(m.elements.every(Number.isFinite), 'MATRIX');
    for (const mesh of skins) {
      const skeleton = mesh.skeleton;
      let owner = mesh;
      while (owner && associations.get(owner)?.nodes === undefined) owner = owner.parent;
      const ids = json.skins[json.nodes[associations.get(owner).nodes].skin].joints;
      requirePose(ids.length > 0 && skeleton.bones.length === ids.length &&
        skeleton.boneInverses.length === ids.length && ids.every((id, i) =>
          skeleton.bones[i]?.isBone && skeleton.bones[i] === nodes.get(id)), 'SKIN');
      skeleton.boneInverses.forEach(matrix);
      stats.joints += ids.length;
    }
    // Three r180 emits exactly one track per verified TRS channel, in source order.
    const targets = clips.map((clip, i) => {
      const channels = json.animations[i].channels;
      requirePose(clip.tracks.length === channels.length && channels.length > 0 &&
        Number.isFinite(clip.duration) && clip.duration >= 0, 'CLIP');
      stats.tracks += channels.length;
      return channels.map(({target}, j) => {
        const node = nodes.get(target.node), track = clip.tracks[j];
        const key = {translation:'position', rotation:'quaternion', scale:'scale'}[target.path];
        requirePose(node && key && track.name === (node.name || node.uuid) + '.' + key, 'TARGET');
        const path = THREE.PropertyBinding.parseTrackName(track.name);
        requirePose(!path.objectName && path.propertyName === key && path.propertyIndex === undefined &&
          THREE.PropertyBinding.findNode(root, path.nodeName) === node, 'TARGET');
        return {node, key};
      });
    });
    const world = new THREE.Scene(), box = new THREE.Box3(), point = new THREE.Vector3();
    const refresh = () => {
      world.updateMatrixWorld(true);
      for (const node of objects) {
        matrix(node.matrix);
        matrix(node.matrixWorld);
      }
      for (const mesh of skins) {
        matrix(mesh.bindMatrix);
        matrix(mesh.bindMatrixInverse);
        mesh.skeleton.update();
        requirePose(mesh.skeleton.boneMatrices.every(Number.isFinite), 'BONES');
      }
    };
    const sample = (index, visit) => {
      const clip = clips[index], mixer = new THREE.AnimationMixer(root);
      try {
        const action = mixer.clipAction(clip).setLoop(THREE.LoopOnce, 1).play();
        // Inspect the active PropertyMixer, not a second name-only lookup.
        targets[index].forEach(({node, key}, j) => {
          const b = action._propertyBindings[j]?.binding;
          requirePose(b?.node === node && b.targetObject === node &&
            b.resolvedProperty === node[key], 'BINDING');
        });
        for (let step = 0; step < 4; step++) {
          const time = clip.duration * (step / 4);
          mixer.setTime(time);
          requirePose(action.isRunning() && action.time === time, 'TIME');
          refresh();
          visit(step);
        }
      } finally {
        mixer.stopAllAction();
        mixer.uncacheRoot(root);
      }
    };
    const positions = new Float64Array(vertices * 3);
    const scan = (fit, initial) => {
      let offset = 0, changed = false;
      for (const mesh of meshes) {
        const count = mesh.geometry.getAttribute('position').count;
        for (let i = 0; i < count; i++) {
          mesh.getVertexPosition(i, point).applyMatrix4(mesh.matrixWorld);
          const {x, y, z} = point;
          requirePose(Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z), 'VERTEX');
          if (fit) box.expandByPoint(point);
          else if (initial) point.toArray(positions, offset);
          else if (x !== positions[offset] || y !== positions[offset+1] ||
                   z !== positions[offset+2]) changed = true;
          offset += 3;
        }
      }
      requirePose(offset === positions.length, 'COUNT');
      return changed;
    };
    const clear = renderer.getClearColor(new THREE.Color()), alpha = renderer.getClearAlpha();
    try {
      world.background = null;
      world.add(root);
      for (const mesh of meshes) mesh.frustumCulled = false;
      // Fit once to the union of all sampled deformations. Never follow the moving subject.
      clips.forEach((_, i) => sample(i, () => scan(true, false)));
      const sphere = box.getBoundingSphere(new THREE.Sphere()), r = sphere.radius;
      requirePose(r > 0 && Number.isFinite(r), 'BOUNDS');
      const half = r * 1.08;
      const camera = new THREE.OrthographicCamera(-half, half, half, -half, r * 0.1, r * 6);
      camera.position.set(0.35, 0.22, 1).setLength(3 * r).add(sphere.center);
      camera.lookAt(sphere.center);
      camera.updateMatrixWorld(true);
      matrix(camera.projectionMatrix);
      matrix(camera.matrixWorldInverse);
      for (const [color, power, x, y, z] of [
        [0xfff2e0, 2.1, -3, 4, 4], [0xe2edff, 1.25, 4, 1, 3], [0xffeddc, 1.5, 1, 3, -4]
      ]) {
        const light = new THREE.DirectionalLight(color, power);
        light.position.set(x, y, z);
        world.add(light);
      }
      renderer.setClearColor(0, 0);
      const pixels = new Uint8Array(256 * 256 * 4), baseline = new Uint8Array(pixels.length);
      clips.forEach((_, i) => {
        let moving = false, visible = false;
        sample(i, step => {
          if (scan(false, step === 0)) moving = true;
          renderer.clear();
          renderer.render(world, camera);
          gl.readPixels(0, 0, 256, 256, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
          requirePose(!gl.isContextLost() && gl.getError() === gl.NO_ERROR, 'DRAW');
          if (step === 0) baseline.set(pixels);
          let covered = 0;
          for (let j = 3; j < pixels.length; j += 4) {
            if (pixels[j]) covered++;
            if ((pixels[j] || baseline[j]) && (pixels[j] !== baseline[j] ||
                pixels[j-1] !== baseline[j-1] || pixels[j-2] !== baseline[j-2] ||
                pixels[j-3] !== baseline[j-3])) visible = true;
          }
          requirePose(covered > 0, 'EMPTY');
          stats.minPixels = Math.min(stats.minPixels, covered);
          stats.maxPixels = Math.max(stats.maxPixels, covered);
          stats.samples++;
        });
        if (moving) stats.movingClips++;
        if (visible) stats.visibleClips++;
      });
      return stats;
    } finally {
      world.clear();
      for (const [mesh, value] of culling) mesh.frustumCulled = value;
      renderer.setClearColor(clear, alpha);
      root.updateMatrixWorld(true);
      for (const mesh of skins) mesh.skeleton.update();
    }
  } catch {
    throw Error(failure);
  }
}
"""
