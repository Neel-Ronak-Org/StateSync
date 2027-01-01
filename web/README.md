# Web app

React, TypeScript and Vite, with Tailwind and shadcn/ui. What it does, screen by screen:

- `src/api/`: the one place that talks to the backend, and the shapes it sends.
- `src/features/`: a folder per screen: `chat` and `ask`, `inspect` (how an answer came about), `workspaces`,
  `library` (databases and documents), `auth`, `shell` (navigation).
- `src/charts/`: the one place a chart is drawn. `check.ts` refuses anything but a plain chart first.

Answers, rows and documents are untrusted text. They are only ever shown as text: the lint rules refuse
`dangerouslySetInnerHTML` and `eval`, and nginx serves the page under a policy that allows no inline script.

```bash
npm install
npm run dev          # http://localhost:5173, using the running app on :3000 (or STATESYNC_URL)
npm run lint && npm run test:unit
npm run test:e2e     # the built app in a real browser, with a fake backend
```
