# Turning sign-in on and off

For the owner of the project. Sign-in is **off** today. Nothing here has been run against your database or your Supabase project.

## Before you decide

- **This does not put the platform online.** `demo_apps/start_demo.ps1` listens on this computer only, and the API accepts browser requests from `localhost:5173` only. With sign-in on, the people who use this computer sign in. Hosting it for others is a separate job.
- **You become the operator.** Your apps, runs and gate results stay as they are and only you see them.
- **Other users** see only their own things, get no AI features, can use only public `https` chatbots, send at most 2,000 messages a day, and can have 2 runs and 1 suite being made at a time.
- **Invite only people you trust.** Each can send those 2,000 messages from your computer to any public address, and the number of apps, imports, facts and versions is not limited.

## Turning it on

Do the steps in this order. Run the commands in the main folder.

### 1. Back up the database

If your Supabase plan has downloadable backups (**Database > Backups**), take one. Otherwise, with the PostgreSQL client tools installed (the same major version as the server, or newer):

```powershell
pg_dump -h HOST -p 5432 -U USER -d postgres -n public -Fc -f "$HOME\qe-backup.dump"
```

`HOST` and `USER` are those in your `DATABASE_URL`. It asks for the password. Keep the file outside the project: it holds your data. This command was not tried here.

### 2. Apply the database changes

In Supabase's **SQL Editor**, see what is applied:

```sql
select filename from schema_migrations order by filename;
```

Then apply what is missing:

```powershell
.venv\Scripts\python scripts\apply_migration.py
```

It applies every file that is missing and prints their names. Sign-in needs `014_owners.sql` (and `015_app_keys.sql` for step 4). `016` and `017` are for marking judge verdicts and archiving apps, and are applied too. These four only add columns, tables and indexes: no existing row is changed.

### 3. Set up Supabase

Names in Supabase's dashboard can differ a little.

1. **Authentication > Sign In / Providers**: turn **off** "Allow new users to sign up". Leave "Allow anonymous sign-ins" off. **Do not skip this:** the API accepts every signed-in user of the project, and the public key is visible in the dashboard's code.
2. **Authentication > Users > Add user > Create new user**: your own e-mail and a password. Copy the **User UID**.
3. **Authentication > URL Configuration**: set **Site URL** to `http://localhost:5173`. Invite links open it.
4. **Project Settings**: note the **Project URL** and the **anon** (or **publishable**) key. **Never** use the `service_role` or a **secret** key anywhere in this project.

### 4. Add the settings

In `.env` in the main folder:

```
QE_SUPABASE_URL=https://YOUR-PROJECT.supabase.co
QE_OPERATOR_ID=the User UID from step 3
```

- `QE_ADMIN_KEY` must stay set. It now stands for your account.
- `QE_MASTER_KEY`: needed if you invite others. They cannot name a variable of `.env`, so their chatbot's key is typed on screen and stored encrypted. Make one with `python -c "import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())"`. If it is lost or changed, stored keys must be typed again.
- `QE_SUPABASE_JWT_SECRET`: only if your project still signs tokens with the legacy JWT secret (**Project Settings > JWT Keys**). New projects need nothing.

In `frontend\.env` (copy `frontend\.env.example` if it does not exist):

```
VITE_SUPABASE_URL=https://YOUR-PROJECT.supabase.co
VITE_SUPABASE_ANON_KEY=the anon or publishable key
```

### 5. Restart

```powershell
.\demo_apps\stop_demo.ps1
.\demo_apps\start_demo.ps1
```

### 6. Check that it works

1. `start_demo.ps1` still prints **OK: Database connection works.**
2. Open `http://localhost:5173`. A **Sign in** screen appears.
3. Sign in. Your old apps and runs are there, and there is a **Sign out** button.
4. In PowerShell, `Invoke-RestMethod http://127.0.0.1:8010/me` is refused: "sign in, or send the admin key".
5. To invite somebody: **Authentication > Users > Invite user**. The link opens the dashboard, which asks for a password. They see empty lists.

## What could go wrong

| What you see | Likely cause | What to do |
|---|---|---|
| Every page fails with an error 500 | Sign-in is on and step 2 was not done | Apply the migrations, or turn sign-in off |
| `start_demo.ps1` warns about the database, and the API says "the admin key has no account" | `QE_OPERATOR_ID` is empty or not a user id | Put your User UID there |
| You are signed in, but your apps are gone and there are no AI features | `QE_OPERATOR_ID` is another user's id | Put your own User UID there and restart |
| Right password, but the screen says "sign in, or send the admin key" | The project uses the legacy JWT secret, or `QE_SUPABASE_URL` is another project | Set `QE_SUPABASE_JWT_SECRET`, or correct the URL. You can type the admin key on the same screen meanwhile |
| The sign-in screen asks only for the admin key | `frontend\.env` lacks the two `VITE_` lines, or the dashboard was not restarted | Add them and restart |
| Nobody can sign in | Supabase cannot be reached | Wait. The admin key still works. After a failed read of Supabase's keys, tokens can be refused for up to a minute |
| A user you deleted can still use it | Their token stays good until it ends (one hour unless you changed it) | Wait, or turn sign-in off |
| The GitHub release check does not find a user's app | It uses the admin key, which is your account only | Run the check on your own apps |

## Turning it off

1. Press **Sign out** in the dashboard.
2. In `.env`, empty `QE_SUPABASE_URL`. **Keep `QE_OPERATOR_ID`.** Without it, apps that you made while signed in count as another user's: they need a public `https` address and cannot use a key variable, so local demo chatbots stop working.
3. In `frontend\.env`, empty the two `VITE_SUPABASE_` lines.
4. Restart as in step 5.

Nothing is deleted, and the database changes can stay. The API again serves this computer only. Apps that other users made stay, and you now see them.

## What protects the data, and what was tested

- The API checks every id that a request names against its owner, and another user's thing is answered like one that does not exist. The check is in the API, not in the database.
- Every table that the migrations make has row level security with no policy, so the public key cannot read the tables through Supabase directly. A table that you make by hand needs the same.
- Tested with made-up users and tokens, in memory and on a temporary local PostgreSQL: each route with another user's ids, the lists, and ids in request bodies.
- **Not tested:** a real Supabase project (a real token, its key address, invite links, the screens against it), and hosting.
