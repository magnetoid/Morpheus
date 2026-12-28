/* "View in 3D": the window, and the viewer inside it. The library and the model are fetched
   the first time a shopper opens the window, never with the page. */
(() => {
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  function build(dialog) {
    const stage = dialog.querySelector('[data-m3d-stage]');
    const wait = dialog.querySelector('[data-m3d-wait]');
    const room = dialog.querySelector('[data-m3d-room]');
    const viewer = document.createElement('model-viewer');
    const set = values => Object.entries(values).forEach(([k, v]) => viewer.setAttribute(k, v));
    set({
      alt: dialog.dataset.alt, 'camera-controls': '', 'touch-action': 'none', 'camera-orbit': '30deg 74deg 105%',
      'min-camera-orbit': 'auto 0deg auto', 'max-camera-orbit': 'auto 95deg auto', 'interaction-prompt': 'none',
      'shadow-intensity': '1', 'shadow-softness': '.8', 'tone-mapping': 'neutral',
    });
    if (!calm.matches) set({ 'auto-rotate': '', 'auto-rotate-delay': '600', 'rotation-per-second': '16deg' });
    if ('room' in dialog.dataset) {
      // The phone's own room view, at the size the model was drawn in.
      set({ ar: '', 'ar-modes': 'scene-viewer webxr quick-look', 'ar-scale': 'fixed' });
      room.hidden = false;
      viewer.append(room);
    }
    const sides = dialog.querySelectorAll('[data-m3d-side]');
    const press = chosen => sides.forEach(b => b.setAttribute('aria-pressed', String(b === chosen)));
    const stop = () => viewer.removeAttribute('auto-rotate');
    sides.forEach(b => b.addEventListener('click', () => {
      stop();
      viewer.resetTurntableRotation(0);
      viewer.cameraOrbit = b.dataset.m3dSide;
      viewer.fieldOfView = 'auto';
      press(b);
    }));
    viewer.addEventListener('camera-change', e => {
      if (e.detail.source === 'user-interaction') { stop(); press(null); }
    });
    viewer.addEventListener('load', () => {
      // A mat or a pad shows nothing from the side: look down on it.
      const size = viewer.getDimensions();
      if (size.y < Math.max(size.x, size.z) / 5) {
        viewer.cameraOrbit = '30deg 46deg 105%';
        viewer.jumpCameraToGoal();
      }
      wait.hidden = true;
      const phone = dialog.querySelector('[data-m3d-phone]');
      if (phone) phone.hidden = viewer.canActivateAR;
    });
    const failed = () => {
      viewer.remove();
      delete dialog.dataset.built;
      if (room) { room.hidden = true; stage.append(room); }
      wait.textContent = dialog.dataset.failed;
      wait.hidden = false;
    };
    viewer.addEventListener('error', failed);
    dialog.dataset.built = '1';
    wait.dataset.text ||= wait.textContent;
    wait.textContent = wait.dataset.text;
    import(dialog.dataset.library).then(() => {
      viewer.setAttribute('src', dialog.dataset.model);
      stage.append(viewer);
    }).catch(failed);
  }

  document.addEventListener('click', event => {
    const opener = event.target.closest('[data-m3d-open]');
    if (opener) {
      const dialog = document.getElementById(opener.dataset.m3dOpen);
      if (!dialog) return;
      dialog.showModal();
      if (!dialog.dataset.built) build(dialog);
      return;
    }
    const dialog = event.target.closest('dialog.m3d');
    if (dialog && (event.target === dialog || event.target.closest('[data-m3d-close]'))) dialog.close();
  });
})();
