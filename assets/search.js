const query = document.getElementById('search');
const results = document.getElementById('results');

query.addEventListener('input', () => {
  let total = 0;
  const term = query.value.trim().toLowerCase();
  document.querySelectorAll('#categories .category, .featured-block').forEach((section) => {
    let count = 0;
    section.querySelectorAll('.project').forEach((project) => {
      const text = project.dataset.search ?? project.textContent;
      const match = text.toLowerCase().includes(term);
      project.hidden = !match;
      if (match) count++;
    });
    section.hidden = !count;
    total += count;
  });
  results.textContent = term
    ? total + ' matching project' + (total === 1 ? '' : 's') + ' across the site.'
    : '';
});
