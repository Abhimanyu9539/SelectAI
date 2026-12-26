// The line: a choice sets data-state on #line, and styles.css shows the matching panel and gates.
const line = document.getElementById('line');

line.addEventListener('click', (event) => {
  const button = event.target.closest('[data-go]');
  if (!button) return;
  const state = button.dataset.go;

  line.classList.add('played'); // ends the opening animation if it is still running
  line.dataset.state = state;

  // The button that was clicked is hidden now, so move the focus to what replaced it.
  const target = state === 'ask' ? '[data-go="run"]' : `.panel[data-show="${state}"] h2`;
  line.querySelector(target).focus();
});
