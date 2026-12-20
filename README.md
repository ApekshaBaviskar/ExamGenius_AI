# ExamGenius AI

## Run
- Windows: double-click `run.bat`
- Mac/Linux: `./run.sh`

Then open http://127.0.0.1:5000

Needs Python 3.10+ and a `.env` file containing `GEMINI_API_KEY=your_key`.
Optional in `.env`: `GEMINI_MODELS=gemini-2.5-flash,gemini-2.0-flash` and `SECRET_KEY=any-long-random-text`.

## New in this version
- Student AI chatbot fixed (floating button, bottom-right of the Student Dashboard)
- Teacher: delete a whole exam (My Exams / Archived / exam page) or a single question
- Teacher <-> Student messaging window (`/messages`, linked from both dashboards, unread badge)
- Login and Register: choose Student or Teacher role (login checks it matches the account)
- Teacher dashboard rebuilt with stats and quick actions
