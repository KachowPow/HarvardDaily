// The Harvard Daily — Crimson page.
// Fetches /api/news and renders The Crimson's Most Read list. Uses textContent, never
// innerHTML, so nothing in the headlines can inject markup into the page.

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function loadNews() {
  const body = $("news-body");
  try {
    const res = await fetch("/api/news");
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
    if (!data.articles.length) {
      body.replaceChildren(el("p", { class: "empty" }, "The Crimson's Most Read list is empty right now."));
      return;
    }
    const [lead, ...rest] = data.articles;
    const link = (article, ...children) =>
      el("a", { href: article.url, target: "_blank", rel: "noopener" }, ...children);

    body.replaceChildren(
      el("article", { class: "news-lead" },
        lead.image ? link(lead, el("img", { src: lead.image, alt: "", loading: "lazy" })) : null,
        el("div", { class: "news-row" },
          el("span", { class: "news-rank" }, "1"),
          el("h3", {}, link(lead, lead.title))
        )
      ),
      el("ol", { class: "news-list" },
        rest.map((article, i) =>
          el("li", { class: "news-row" },
            el("span", { class: "news-rank" }, String(i + 2)),
            el("h3", {}, link(article, article.title))
          )
        )
      )
    );
  } catch (err) {
    body.replaceChildren(el("p", { class: "empty" }, `Couldn't load Crimson headlines. ${err.message}`));
  }
}

loadNews();
