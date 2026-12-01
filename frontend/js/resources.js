/* Библиотека знаний и интерактивные карточки. */

function libraryCategoryTitle(id) {
  const item = (S.libraryData?.categories || []).find(x => x.id === id);
  return item ? item.title : 'Материал';
}

function libraryResultsHtml() {
  if (!S.libraryData) return '<div class="load">Загрузка материалов…</div>';
  const query = (S.librarySearch || '').trim().toLocaleLowerCase('ru');
  const articles = S.libraryData.articles.filter(article => {
    const category = libraryCategoryTitle(article.category).toLocaleLowerCase('ru');
    const matchesCategory = S.libraryCategory === 'all' || article.category === S.libraryCategory;
    const haystack = `${article.title} ${article.summary} ${category}`.toLocaleLowerCase('ru');
    return matchesCategory && (!query || haystack.includes(query));
  });
  if (!articles.length) return '<div class="card empty-state"><h3>Материалы не найдены</h3><p class="sm mut">Измените поисковый запрос или выберите другую категорию.</p></div>';
  return `<div class="resource-grid">${articles.map(article => `
    <button class="card resource-card" onclick="openArticle('${esc(article.id)}')">
      <span class="resource-kicker">${esc(libraryCategoryTitle(article.category))} · ${article.read_time} мин</span>
      <h3>${esc(article.title)}</h3>
      <p class="sm mut">${esc(article.summary)}</p>
      <span class="resource-open">Открыть материал <span aria-hidden="true">→</span></span>
    </button>`).join('')}</div>`;
}

function filterLibrary(value) {
  S.librarySearch = value;
  const results = document.getElementById('library-results');
  if (results) results.innerHTML = libraryResultsHtml();
}

function selectLibraryCategory(id) {
  S.libraryCategory = id;
  R();
}

V.library = () => {
  const data = S.libraryData;
  if (!data) return '<div class="load">Загрузка библиотеки…</div>';
  const total = data.articles.length;
  const categories = [{ id: 'all', title: 'Все материалы' }, ...data.categories];
  return `<div class="resource-heading pop">
      <div><span class="eyebrow">ЦЕНТР ЗНАНИЙ</span><h1>Библиотека знаний</h1>
      <p class="mut">Короткие инструкции и памятки, к которым можно вернуться в любой момент.</p></div>
      <div class="resource-count"><b>${total}</b><span>материалов</span></div>
    </div>
    <div class="card resource-search-card">
      <label class="search-wrap"><span aria-hidden="true">⌕</span><input id="library-search" class="in" type="search" placeholder="Поиск по материалам…" value="${esc(S.librarySearch)}" oninput="filterLibrary(this.value)"></label>
      <div class="resource-filters">${categories.map(category => `<button class="filter-chip ${S.libraryCategory === category.id ? 'on' : ''}" onclick="selectLibraryCategory('${esc(category.id)}')">${esc(category.title)}</button>`).join('')}</div>
    </div>
    <div id="library-results" class="resource-results">${libraryResultsHtml()}</div>`;
};

async function openArticle(id) {
  try {
    S.article = await api('GET', `/library/${encodeURIComponent(id)}`);
    S.v = 'article'; R(); scrollTo(0, 0);
  } catch (e) { toast(e.message); }
}

V.article = () => {
  const article = S.article;
  if (!article) return '<div class="load">Открываем материал…</div>';
  const sections = article.sections.map((section, index) => `
    <section class="article-section">
      <div class="article-section-num">${String(index + 1).padStart(2, '0')}</div>
      <div><h2>${esc(section.title)}</h2>
        ${(section.paragraphs || []).map(p => `<p>${esc(p)}</p>`).join('')}
        ${section.bullets?.length ? `<ul class="article-list">${section.bullets.map(item => `<li>${esc(item)}</li>`).join('')}</ul>` : ''}
        ${section.note ? `<div class="article-note"><b>Важно</b><p>${esc(section.note)}</p></div>` : ''}
      </div>
    </section>`).join('');
  return `<button class="back-link" onclick="go('library')">← Назад в библиотеку</button>
    <article class="card article-card pop">
      <div class="article-meta"><span>${esc(libraryCategoryTitle(article.category))}</span><span>${article.read_time} минуты чтения</span></div>
      <h1>${esc(article.title)}</h1><p class="article-lead">${esc(article.summary)}</p>
      <div class="article-body">${sections}</div>
      <div class="article-footer"><span>Материал Академии безопасности</span><button class="btn s" onclick="go('library')">К другим материалам</button></div>
    </article>`;
};

V.cards = () => {
  const data = S.flashcardData;
  if (!data) return '<div class="load">Загрузка карточек…</div>';
  const total = data.decks.reduce((sum, deck) => sum + deck.total, 0);
  const known = data.decks.reduce((sum, deck) => sum + deck.known, 0);
  const repeat = data.decks.reduce((sum, deck) => sum + deck.repeat, 0);
  const unseen = total - known - repeat;
  return `<div class="resource-heading pop">
      <div><span class="eyebrow">ТРЕНАЖЁР ПАМЯТИ</span><h1>Интерактивные карточки</h1>
      <p class="mut">Проверьте себя: сначала прочитайте вопрос, затем откройте ответ и отметьте, насколько хорошо его знаете.</p></div>
      <div class="resource-count"><b>${total}</b><span>карточек</span></div>
    </div>
    <div class="card card-stats">
      <div><b>${known}</b><span>Знаю</span></div><div><b>${repeat}</b><span>Повторить</span></div><div><b>${unseen}</b><span>Не просмотрено</span></div>
      <div class="card-stats-bar"><i style="width:${total ? known / total * 100 : 0}%"></i></div>
    </div>
    <h2 class="section-heading">Выберите тему</h2>
    <div class="resource-grid">${data.decks.map(deck => `<button class="card deck-card" onclick="openDeck('${esc(deck.id)}')">
      <span class="resource-kicker">${esc(deck.category)} · ${deck.total} карточек</span>
      <h3>${esc(deck.title)}</h3><p class="sm mut">${esc(deck.description)}</p>
      <div class="deck-progress"><div><span>Знаю</span><b>${deck.known}</b></div><div><span>Повторить</span><b>${deck.repeat}</b></div><div><span>Осталось</span><b>${deck.unseen}</b></div></div>
      <div class="bar"><i style="width:${deck.total ? deck.known / deck.total * 100 : 0}%"></i></div>
      <span class="resource-open">Начать повторение <span aria-hidden="true">→</span></span>
    </button>`).join('')}</div>`;
};

async function openDeck(id) {
  try {
    S.activeDeck = await api('GET', `/flashcards/${encodeURIComponent(id)}`);
    S.cardIndex = 0; S.cardFlipped = false;
    S.v = 'deck'; R(); scrollTo(0, 0);
  } catch (e) { toast(e.message); }
}

function flipCard() {
  S.cardFlipped = !S.cardFlipped;
  R();
}

function moveCard(delta) {
  if (!S.activeDeck) return;
  const next = S.cardIndex + delta;
  if (next < 0 || next >= S.activeDeck.cards.length) return;
  S.cardIndex = next; S.cardFlipped = false; R();
}

async function rateCard(status) {
  const card = S.activeDeck?.cards[S.cardIndex];
  if (!card) return;
  try {
    await api('POST', '/flashcards/review', { card_id: card.id, status });
    card.status = status;
    S.flashcardData = await api('GET', '/flashcards');
    toast(status === 'known' ? 'Отмечено: знаю' : 'Добавлено в повторение');
    if (S.cardIndex < S.activeDeck.cards.length - 1) {
      S.cardIndex += 1; S.cardFlipped = false;
    }
    R();
  } catch (e) { toast(e.message); }
}

V.deck = () => {
  const deck = S.activeDeck;
  if (!deck) return '<div class="load">Открываем набор…</div>';
  const card = deck.cards[S.cardIndex];
  if (!card) return '<div class="card"><p>В этом наборе пока нет карточек.</p><button class="btn" onclick="go(\'cards\')">Назад к наборам</button></div>';
  const statusLabel = card.status === 'known' ? 'Вы отметили: знаю' : card.status === 'repeat' ? 'Вы отметили: нужно повторить' : 'Вы ещё не оценивали эту карточку';
  const pct = (S.cardIndex + 1) / deck.cards.length * 100;
  const isLast = S.cardIndex === deck.cards.length - 1;
  return `<button class="back-link" onclick="go('cards')">← К наборам карточек</button>
    <div class="deck-heading"><div><span class="eyebrow">${esc(deck.category)}</span><h1>${esc(deck.title)}</h1><p class="mut">${esc(deck.description)}</p></div><div class="deck-counter">${S.cardIndex + 1} <span>/ ${deck.cards.length}</span></div></div>
    <div class="deck-progress-top"><div class="bar"><i style="width:${pct}%"></i></div><span>${Math.round(pct)}% набора</span></div>
    <button class="flashcard ${S.cardFlipped ? 'is-flipped' : ''}" onclick="flipCard()" aria-label="Перевернуть карточку">
      <span class="flashcard-face flashcard-front"><span class="flashcard-label">ВОПРОС</span><span class="flashcard-text">${esc(card.front)}</span><span class="flashcard-hint">Нажмите, чтобы открыть ответ</span></span>
      <span class="flashcard-face flashcard-back"><span class="flashcard-label">ОТВЕТ</span><span class="flashcard-text">${esc(card.back)}</span><span class="flashcard-explanation">${esc(card.explanation)}</span></span>
    </button>
    <div class="card-status-line">${esc(statusLabel)}</div>
    ${S.cardFlipped ? `<div class="rating-actions"><button class="btn s secondary" onclick="rateCard('repeat')">↻ Нужно повторить</button><button class="btn s" onclick="rateCard('known')">✓ Знаю</button></div>` : `<p class="sm mut card-instruction">Вспомните ответ самостоятельно, затем переверните карточку.</p>`}
    <div class="card-navigation"><button class="btn s secondary" onclick="moveCard(-1)" ${S.cardIndex === 0 ? 'disabled' : ''}>← Назад</button>${isLast ? `<button class="btn s" onclick="go('cards')">К наборам карточек</button>` : `<button class="btn s secondary" onclick="moveCard(1)">Пропустить →</button>`}</div>`;
};
