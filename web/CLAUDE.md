# Web app

- React + TypeScript with Vite. Run `npm run check` (types, tests, build) before finishing.
- `npm run dev` serves http://127.0.0.1:5173 and forwards `/api` to the API on port 8000.
- All visible text is in `src/i18n.ts`, in Vietnamese and English.
- The server writes messages in English. Their Vietnamese is in `src/messages.json`; a Python test
  (`tests/unit/test_web_messages.py`) fails when one has none.
- Show every fact with its status and a link to its source.
- Never render server or web page text as HTML.
- Dates and times are picked with `src/Pickers.tsx`. Required fields have a red `*`.
- Colours are the purple palette in `src/styles.css`.
- The page's own photos are listed with their authors in `src/photos.ts`.
- A place shows a credited Wikimedia Commons photo or a drawing labelled as one (`src/Picture.tsx`).
