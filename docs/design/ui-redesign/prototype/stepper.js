// Shared stepper (spec 5.7): the ‹ n/N › pill, one dash per step and a small label underneath. The Emotion demo chain and
// the Marks model switcher both render through it, so the two controls cannot drift apart.

// Pure view model: index -1 means nothing chosen yet (shows 0/N with no current dash).
export function stepperView({ index, total }) {
  const at = Number.isInteger(index) && index >= 0 && index < total ? index : -1;
  const dashes = Array.from({ length: Math.max(0, total) }, (_, i) => {
    if (i === at) return 'current';
    return i < at ? 'done' : 'todo';
  });
  return { position: at + 1, total, dashes };
}

// Writes the view model into a .stepper element (pill position, dashes, label).
export function renderStepper(root, { index, total, label = '' }) {
  const view = stepperView({ index, total });
  root.querySelector('.stepper-pos b').textContent = String(view.position);
  root.querySelector('.stepper-total').textContent = String(view.total);
  const list = root.querySelector('.stepper-dashes');
  while (list.children.length < view.total) list.append(document.createElement('li'));
  while (list.children.length > view.total) list.lastElementChild.remove();
  view.dashes.forEach((state, i) => {
    const dash = list.children[i];
    dash.setAttribute('aria-current', String(state === 'current'));
    dash.classList.toggle('done', state === 'done');
  });
  root.querySelector('.stepper-label').textContent = label;
  return view;
}
