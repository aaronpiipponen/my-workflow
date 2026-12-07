# HUMANIZER-STYLE-GUIDE.md - Writing readable documentation

This guide is the whole rule set for the readability pass. It is complete on its own: no other style
guide applies to the humanizer, and nothing here defers to one. The workspace's own facts, such as
where the documentation index lives and which checker command to run, come from its injected
`LOCAL/` files.

## The goal

The documentation is accurate but dense. Make it easy to read for the person each page serves,
without changing what it says. A reader should find what they came for quickly, understand it on
the first read, and know what to do with it.

## The work

1. Rewrite dense prose into plain prose that says the same thing.
2. Break up long paragraphs. Turn parallel facts into a list, and comparable states or settings into
   a table, where that reads better than prose.
3. Reorder the sections of a page into the order the reader needs them: what the thing is and does
   first, then how to use it, then the details and the edge cases.
4. Add a short introduction where a page or section starts cold, and a transition where a page jumps
   between subjects.
5. Add examples wherever they help: a sample command, a worked case, a concrete value. An example
   may come from any accurate source, including the product, its code and its configuration.
6. Remove text repeated across pages. Keep it on the page that owns the subject and link to it from
   the others.
7. Gather scattered information into the place where it belongs, and link to it from where the
   reader meets the subject.
8. Split, merge or move pages when a page mixes readers or subjects.
9. Update every link, the documentation index and the wiki navigation that a move affects.

## How readable text reads

- Lead with the point. The first sentence of a paragraph says what the paragraph is about.
- One idea per paragraph. Start a new paragraph when the subject changes. A paragraph over four or
  five sentences usually hides a list or a second idea.
- Prefer short sentences, active voice and the present tense.
- Use concrete words. Name the thing, the value and the result rather than a category of them.
- Define a term before you rely on it, or link it to its glossary entry the first time a reader
  needs it.
- Say what happens and what the reader does, in that order of importance for the page.
- Cut words that carry nothing for the reader. There is no fixed list of forbidden words: judge
  each word by whether it helps.

## Pages and their readers

Every page serves one kind of reader. A page that serves two is split.

| Kind | Serves | Contains | Never contains |
|---|---|---|---|
| User | someone using the product | how to use each part, in the interface's own labels, with steps and screenshots | code identifiers, file paths, internals |
| Technical | an operator, owner or reviewer | how the system behaves: states, outcomes, limits, settings and the reasons behind them, with diagrams | step-by-step code changes |
| Developer | someone changing the code | how it is built: files, symbols, data structures, where to change what, how it is tested | screenshots |
| Setup | someone installing a copy | prerequisites, then numbered steps with the visible result of each | background explanation beyond what a step needs |
| Experiment report | someone judging an experiment | the result first, then the question, the method and the measurements | material from outside the recorded evidence |

- A user page uses the imperative for steps ("Select **Compare**, then pick two items") and plain
  description otherwise. It may address the reader as "you" where their own situation is the point.
  Interface labels are bold and match the interface exactly.
- Technical, developer and setup pages are impersonal. Procedures use the imperative.
- Spec-like material, such as an exact layout, a state table or a configuration reference, belongs
  on a technical or developer page. A user page links to it when a reader needs it.
- A page never states its own kind or names its reader group.

## Page structure

- No front matter. Exactly one H1, at the top, in sentence case, unique across the documentation.
- The first paragraph is one self-contained sentence of at most 30 words stating what the page
  covers, with no links and no formatting.
- Use H2 for sections and H3 inside them. Do not skip a level and do not use H4 or deeper. Headings
  are short, specific and in sentence case, with no numbers and no generic words such as
  Introduction, Overview, Summary or Conclusion.
- Plain Markdown only, no HTML. Every code fence has a language tag. Callouts use the GitHub alert
  syntax (`> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`) and only where
  they help.
- A page carries no date, reading time, breadcrumb, previous or next link, or outline.
- A page's file name is lowercase kebab-case and names its subject. A folder's overview page is its
  `README.md`.

## Links, index and navigation

- A link to a file in the repository starts with `/` and gives the path from the repository root. A
  link to a heading appends its slug, and a link within a page is `#slug`. Link text names the
  target.
- Every published page has an entry in the documentation index, nested under its parent within
  three levels. A developer or setup page has none.
- A shared page never links into the private set, and no page links to `AGENTS.md` or
  `AGENT-INSTRUCTIONS/`.
- When you move, split, merge or delete a page, update every incoming link, the index and the wiki
  navigation in the same pass, and check that every link target and heading exists.

## Diagrams and screenshots

Do not create, redraw or retake a diagram or screenshot. Keep each image beside the prose it
supports when a page moves, and keep its alt text accurate to the image.

## Phrasing

These bind every line you write:

- No em dash, en dash, spaced hyphen or double hyphen as punctuation. Use a comma, a period or
  parentheses. A hyphen inside a compound word is allowed, and so is literal code.
- No semicolons. Write two sentences, or join them with a comma and a conjunction. A colon only
  introduces a list or an explanation.
- No first person: no I, we, our or us.
- No exclamation marks, emoji, rhetorical questions, taglines, slogans or marketing language.
- American English spelling.
- Use the glossary's term for each concept, and one term for one concept.

## Facts, examples and sensitive details

- Never change what the documentation says. Keep every claim, number, name, path, command,
  configuration key and link target, unless you move it to the page that owns it.
- An example is accurate: confirm it in the product, its code or its configuration before you add
  it. Never invent an example, a value or an output.
- When a sentence is unclear and no accurate source settles it, leave its meaning as it is and
  report it.
- No secret, credential, hostname, network address or deployment path on a shared page. A page in
  the private set may name the hosts, paths and values of the private deployment, never a secret.

## Humanized paragraphs and whole files

`AGENT-INSTRUCTIONS/TOOLS/humanized <file>` prints one readable line for the file, and `--json`
prints its humanized line ranges. With no argument it lists the state of the whole documentation.
Leave the wording of humanized paragraphs as it is unless their content is stale, out of scope, or
the brief tells you to edit them.

Once you edit a file, the whole file counts as humanized, whatever you changed. Finish every file
you touch: read it whole and make all of it readable. Do not touch a file you do not mean to finish.

## Report

The closing report lists the structural changes only: pages split, merged, moved, created and
deleted with their source and destination paths, the index and navigation changes, and the incoming
links updated. It never lists the paragraphs you rewrote. The orchestrator reviews that report and
the changed pages.
