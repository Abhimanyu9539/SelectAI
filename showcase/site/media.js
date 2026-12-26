// Workflow clips: play while on screen, pause when not. With reduced motion they never start by themselves.
// Their controls are always there, to pause them or watch them full screen.

const clips = [...document.querySelectorAll('.flow video')];
const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');

function setUp() {
  if (reduce.matches) {
    for (const v of clips) v.pause();
    return null;
  }
  const seen = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) {
        target.play().catch(() => {}); // refused: the visitor can still press play
      } else {
        target.pause();
      }
    }
  }, { threshold: 0.5 });
  for (const v of clips) seen.observe(v);
  return seen;
}

let observer = setUp();
reduce.addEventListener('change', () => {
  observer?.disconnect();
  observer = setUp();
});
