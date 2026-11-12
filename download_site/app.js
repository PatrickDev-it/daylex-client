document.documentElement.classList.add('js');
const choices = [...document.querySelectorAll('[data-platform]')];
function select(platform) {
  for (const choice of choices) {
    const selected = choice.dataset.platform === platform;
    choice.classList.toggle('selected', selected);
    if (selected) choice.setAttribute('aria-current', 'true');
    else choice.removeAttribute('aria-current');
    document.getElementById(choice.dataset.platform).hidden = !selected;
  }
}
for (const choice of choices) choice.addEventListener('click', event => {
  event.preventDefault();
  select(choice.dataset.platform);
});
select(location.hash === '#macos' || /Mac|iPhone|iPad/.test(navigator.platform) ? 'macos' : 'windows');
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) if (entry.isIntersecting) {
      entry.target.classList.add('arrive'); observer.unobserve(entry.target);
    }
  }, {threshold: .12});
  document.querySelectorAll('h1,.intro>p,.text-link,.download-panel,.section-heading>* ,.steps>li,.faq h2,details,footer>*').forEach(element => observer.observe(element));
}
