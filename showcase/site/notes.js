// Marks the note being read in the contents list: the last one whose top has passed the header.
const links = [...document.querySelectorAll('.notes__entries a')]
  .map((a) => [document.getElementById(a.getAttribute('href').slice(1)), a])
  .filter(([note]) => note);

function mark() {
  let current = null;
  for (const [note, a] of links) {
    if (note.getBoundingClientRect().top > 160) break;
    current = a;
  }
  for (const [, a] of links) a.classList.toggle('is-current', a === current);
}
addEventListener('scroll', () => requestAnimationFrame(mark), { passive: true });
mark();

// On a narrow screen the contents list is closed at first, and closes again after a note is picked.
const toc = document.querySelector('.notes__toc');
const narrow = matchMedia('(max-width: 960px)');
const fit = () => { toc.open = !narrow.matches; };
fit();
narrow.addEventListener('change', fit);
// Folding the list moves everything up, so a direct link to a note has to scroll there again.
if (narrow.matches && location.hash) {
  document.fonts.ready.then(() => document.getElementById(location.hash.slice(1))?.scrollIntoView({ behavior: 'instant' }));
}
toc.addEventListener('click', (event) => {
  if (narrow.matches && event.target.closest('a')) toc.open = false;
});
