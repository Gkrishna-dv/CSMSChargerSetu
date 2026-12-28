ChargerSetu — Today’s Updates Only
==================================

This package contains only the source files updated for today’s ChargerSetu work.
It is intended to be copied over the matching files in your old ChargerSetu folder.

IMPORTANT:
- Close the running project before copying.
- Copy folders while preserving the paths inside this ZIP.
- Do not copy backend/.env or frontend/.env from this package over your old environment files.
- Keep your existing PostgreSQL credentials in backend/.env.
- Keep your existing database. The backend startup migration is backward-compatible.

Included work:
- PostgreSQL-compatible backend updates and backward-compatible roaming columns.
- Roaming payment selection and direct/roaming analytics.
- QR payment/session flow and customer complaint flow.
- Charger operations map and branded ChargerSetu logo usage.
- EV compatibility and discovery approval APIs.
- Charger capability and safety-aware dual-gun power allocation.
- Firmware approval workflow and OCPP firmware actions.
- Vite preview host allowance used for the Manus preview.

After copying:
1. Open the old project folder in VS Code.
2. Keep the old backend/.env and frontend/.env files.
3. Run the normal backend and frontend commands from your existing project.
4. If a new dependency is required, run: pnpm install
