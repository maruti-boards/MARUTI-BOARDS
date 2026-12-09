# Maruti Boards

A responsive product catalogue and private inventory workspace for a plywood and boards shop. It uses Python's standard library and SQLite, with no package downloads or paid services.

## Start the website

1. Keep the project folder at `F:\MARUTI BOARDS`.
2. Double-click `run.bat`.
3. Open `http://127.0.0.1:8000` on that computer.
4. Open `http://127.0.0.1:8000/admin` and enter the shop's private admin access code.
5. In **Admin → Store settings**, update both contact numbers, WhatsApp, address and map link. Change the admin access code in the same private panel.

The customer catalogue and admin panel have separate pages and navigation. Customers use `/` and `/account`; the shop team uses `/admin`. Admin APIs require an authenticated admin session. The app starts on the local computer only.

## Customer catalogue and accounts

Customers can create an account with their name, email and phone number, then sign in with their email or phone and password. They can browse active products, view photos and specifications, select quantities with quick buttons or manual entry, and send an enquiry containing several boards and a delivery/project location. Each quantity change is checked by the backend. Customers see **Available** or **Out of stock**; exact stock counts stay in the admin panel. Catalogue and availability changes refresh automatically.

The private enquiry list shows the account name, email, phone, location, requested products and quantities. Customer account details are not included in the public catalogue API. Passwords are stored as salted hashes.

Enquiries start as **Pending**. Adding a board to a selection does not reserve or deduct stock. Changing an enquiry to **Confirmed** checks stock again and deducts the requested quantities in a database transaction. Repeating the confirmation does not deduct twice. Cancelling a confirmed enquiry restores its stock once. Manual stock changes and order movements appear in **Stock history**.

## Shop data and backups

- `storage/maruti.sqlite3` stores customer accounts, admin sessions, products, categories, enquiries, settings and inventory history.
- `storage/uploads/` stores product and category photos uploaded through Admin.
- `static/brand-logo.jpeg` is the supplied Maruti Boards logo.

To back up the website, stop it and copy the full `storage` folder to a safe place. Back it up regularly to retain product photos and database records.

## Workflow checks

From the project folder, run:

```powershell
python -m unittest discover -s tests -v
```

The checks use a temporary database and do not change the shop catalogue.

## Network and deployment

The default address (`127.0.0.1`) keeps the site on the shop computer. To make it available on a trusted local network, start it from PowerShell with:

```powershell
$env:MARUTI_HOST = "0.0.0.0"
python app.py
```

For public hosting, put the app behind a configured HTTPS reverse proxy, set `MARUTI_COOKIE_SECURE=1`, and protect `storage` with regular backups. The built-in server is intended for a small shop deployment and is not an HTTPS server by itself.
