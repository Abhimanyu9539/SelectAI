// The demo, scene by scene. Each scene's caption shows before it runs (record.mjs). Waits for the
// model run inside ctx.speed (4× in the video), and each workflow clip on the page is cut between
// its clip-start and clip-end markers. A scene fails if the app doesn't show what its caption says.
import assert from 'node:assert/strict';

const PEOPLE = { admin: 'admin@demo.test', abhimanyu: 'abhimanyu@demo.test' };
const MODEL_WAIT = 240_000;
const TEMPERATURE = 'What was the average coil temperature at each mill, for coils produced in the last 7 days?';
const DOWNTIME = 'Which mill had the most downtime in the last 7 days?';
const DASHBOARD = 'Plant review';

/** The model didn't answer. ctx.again does the step again. */
export class ModelFailed extends Error {}

/** Signs both people in and opens every page once, so Next's first compile isn't in the video. */
export async function prepare(context, env) {
  const cookies = {};
  const page = await context.newPage();
  for (const [person, email] of Object.entries(PEOPLE)) {
    await context.clearCookies();
    const reply = await context.request.post(`${env.app}/api/auth/login`, { data: { email, password: env.password } });
    assert.equal(reply.status(), 200, `${email} can't sign in: run demo_data.py setup with the same DEMO_PASSWORD`);
    cookies[person] = await context.cookies();
  }
  const nothing = '00000000-0000-0000-0000-000000000000';
  await context.clearCookies();
  await context.addCookies(cookies.admin);
  for (const path of ['/ask', `/c/${nothing}`, `/dashboards/${nothing}`, '/s/none', '/settings/access', '/settings/review',
    `/settings/review/${nothing}`]) {
    await page.goto(env.app + path);
    await page.waitForLoadState('networkidle');
  }
  await page.close();
  return cookies;
}

/** What the video opens on. */
export async function prepareFirstPage(page, context, cookies, env) {
  await context.clearCookies();
  await context.addCookies(cookies.admin);
  await page.goto(`${env.app}/ask`);
  await page.getByLabel('Database').filter({ hasText: 'PLANT_DB' }).waitFor();
}

/** Asks a question on the start page. Returns the conversation's id once its page is open. */
async function ask(ctx, question) {
  const { page, env } = ctx;
  await page.goto(`${env.app}/ask`);
  await page.getByLabel('Database').filter({ hasText: 'PLANT_DB' }).waitFor();
  await ctx.type(page.getByLabel('Your question'), question, 24);
  await ctx.hold(400);
  await ctx.click(page.getByRole('button', { name: 'Ask', exact: true }));
  await page.waitForURL(/\/c\/[0-9a-f-]{36}$/);
  return page.url().split('/').at(-1);
}

/** Waits, sped up, until something shows in the turn. Fails as soon as the turn itself fails. */
async function modelShows(ctx, locator, what) {
  const failed = ctx.page.getByRole('main').getByRole('button', { name: 'Ask again' });
  await ctx.speed(() => locator.or(failed).first().waitFor({ timeout: MODEL_WAIT }));
  if (!(await locator.first().isVisible())) throw new ModelFailed(`expected ${what}, but the turn failed`);
}

const answered = (ctx) => modelShows(ctx, ctx.page.getByRole('group', { name: 'Rate this answer' }), 'an answer');

async function chartShows(ctx) {
  await ctx.page.getByRole('tabpanel').locator('canvas').first().waitFor();
}

export const scenes = [
  {
    caption: 'Ask in plain English. The agent finds the tables and writes the SQL.',
    async run(ctx) {
      const { page } = ctx;
      await ctx.as('admin');
      ctx.mark('clip-start', { name: 'ask' });
      await ctx.again(async () => {
        ctx.state.output = await ask(ctx, 'How many tonnes did each mill produce per day over the last 14 days?');
        await answered(ctx);
      });
      await chartShows(ctx);
      await ctx.hold(4500);
      await ctx.caption('The answer comes with a chart, and an admin can read the SQL behind it.', 500);
      await ctx.click(page.getByRole('tab', { name: 'SQL' }));
      await page.getByRole('region', { name: 'Generated SQL' }).waitFor();
      await ctx.hold(4500);
      ctx.mark('clip-end', { name: 'ask' });
    },
  },
  {
    caption: '“Scrap” has two meanings here, so it asks instead of guessing.',
    async run(ctx) {
      const { page } = ctx;
      ctx.mark('clip-start', { name: 'clarify' });
      await ctx.again(async () => {
        await ctx.caption(this.caption, 0);
        ctx.state.scrap = await ask(ctx, 'How much scrap did each mill have in the last 30 days?');
        const byWeight = page.getByRole('button', { name: /^Coil scrap by weight/ });
        await modelShows(ctx, byWeight, 'the question about scrap');
        await ctx.hold(3000);
        await ctx.caption('It goes on from the same place, with the meaning you picked.', 300);
        await ctx.click(byWeight);
        await answered(ctx);
      });
      await ctx.hold(5000);
      ctx.mark('clip-end', { name: 'clarify' });
    },
  },
  {
    caption: 'This query would read more rows than this account’s limit, so it waits.',
    async run(ctx) {
      const { page } = ctx;
      ctx.mark('clip-start', { name: 'go-ahead' });
      await ctx.again(async () => {
        await ctx.caption(this.caption, 0);
        ctx.state.temperature = await ask(ctx, TEMPERATURE);
        const run = page.getByRole('button', { name: 'Run anyway' });
        await modelShows(ctx, run, 'the go-ahead card');
        await ctx.hold(2500);
        ctx.mark('poster');
        await ctx.hold(1500);
        await ctx.click(page.getByRole('button', { name: 'Show SQL first' }));
        await ctx.hold(4000);
        await ctx.caption('The go-ahead covers this exact query, and nothing else.', 300);
        await ctx.click(run);
        await answered(ctx);
      });
      await ctx.hold(5000);
      ctx.mark('clip-end', { name: 'go-ahead' });
    },
  },
  {
    caption: 'Save the answer to run it again later, or share it with a link.',
    async run(ctx) {
      const { page, env, state } = ctx;
      await ctx.as('admin');
      ctx.mark('clip-start', { name: 'save-share' });
      await page.goto(`${env.app}/c/${state.temperature}`);
      await ctx.click(page.getByRole('button', { name: 'Save query' }));
      await page.getByText('Saved. Find it under').waitFor();
      await ctx.hold(1200);
      await ctx.click(page.getByRole('button', { name: 'Share', exact: true }));
      const link = await page.getByRole('textbox', { name: 'Link' }).inputValue();
      await ctx.hold(2500);

      await ctx.as('abhimanyu');
      await ctx.caption('Abhimanyu is staff: the answer shows, but not the SQL.', 300);
      await page.goto(link);
      await page.getByText('Shared by Admin').waitFor();
      await ctx.hold(3500);
      ctx.mark('clip-poster', { name: 'save-share' });
      const lastRow = page.getByRole('cell', { name: 'Mill 4' });
      await lastRow.scrollIntoViewIfNeeded();
      assert.doesNotMatch(await page.locator('main').innerText(), /\bSELECT\b/, 'SQL on a staff page');
      await ctx.hold(2500);

      await ctx.as('admin');
      await ctx.caption('An admin takes one table away from Abhimanyu.', 300);
      await page.goto(`${env.app}/settings/access`);
      const picker = page.getByRole('combobox', { name: 'User' });
      await ctx.click(picker);
      await ctx.click(page.getByRole('option', { name: PEOPLE.abhimanyu }));
      await ctx.click(page.getByRole('button', { name: 'Add user rule' }));
      const rule = page.getByRole('form', { name: PEOPLE.abhimanyu });
      await ctx.click(rule.getByLabel('All tables, including new ones'));
      await ctx.hold(600);
      await ctx.click(rule.getByLabel('coil_events', { exact: true }));
      await ctx.hold(600);
      await ctx.click(rule.getByRole('button', { name: 'Save' }));
      await rule.getByText('Saved. It applies from their next question.').waitFor();
      await ctx.hold(1800);

      await ctx.as('abhimanyu');
      await ctx.caption('The same link now refuses. Access is checked every time.', 300);
      await ctx.speed(async () => {
        await page.goto(link);
        await page.getByText("You don't have access to the data in this answer.").waitFor();
      }, ' (loading, shown at 4× speed)');
      await ctx.hold(4000);
      ctx.mark('clip-end', { name: 'save-share' });
    },
  },
  {
    caption: 'Pin answers to a dashboard, and let it refresh on a schedule.',
    async run(ctx) {
      const { page, env, state } = ctx;
      await ctx.as('admin');
      ctx.mark('clip-start', { name: 'refresh' });
      await page.goto(`${env.app}/c/${state.output}`);
      await ctx.click(page.getByRole('button', { name: 'Pin to dashboard' }));
      await ctx.type(page.getByLabel('Name of the new dashboard'), DASHBOARD, 40);
      await ctx.click(page.getByRole('button', { name: 'Create and pin' }));
      await page.getByText('Pinned to').waitFor();
      await ctx.hold(1000);
      await page.goto(`${env.app}/c/${state.scrap}`);
      await ctx.click(page.getByRole('button', { name: 'Pin to dashboard' }));
      await ctx.hold(1000);
      await ctx.click(page.getByRole('button', { name: 'Pin report' }));
      await ctx.click(page.getByRole('link', { name: DASHBOARD }));
      await page.waitForURL(/\/dashboards\/[0-9a-f-]{36}/);
      await page.getByRole('article').nth(1).waitFor();
      await ctx.hold(2500);

      await ctx.click(page.getByRole('button', { name: 'Dashboard menu' }));
      await ctx.click(page.getByRole('menuitem', { name: 'Dashboard settings' }));
      await ctx.click(page.getByRole('combobox', { name: 'Refresh by itself' }));
      await ctx.click(page.getByRole('option', { name: 'Daily at' }));
      await ctx.hold(1500);
      await ctx.click(page.getByRole('button', { name: 'Save changes' }));
      await page.getByRole('dialog').waitFor({ state: 'hidden' });

      await ctx.caption('A refresh reruns the saved SQL. The model only writes the line underneath.', 800);
      const refreshing = page.locator('article[aria-busy=true]');
      await ctx.again(async () => {
        await ctx.click(page.getByRole('button', { name: 'Refresh all' }));
        await refreshing.first().waitFor();
        await ctx.speed(() => page.waitForFunction(() => !document.querySelector('article[aria-busy=true]'), null, { timeout: MODEL_WAIT }));
        const id = page.url().match(/dashboards\/([0-9a-f-]{36})/)[1];
        const { reports } = await (await page.request.get(`${env.app}/api/dashboards/${id}`)).json();
        assert(reports.every((r) => r.status === 'ok'), 'a report did not refresh');
        if (!reports.every((r) => r.insight)) throw new ModelFailed('a report has no insight');
      });
      await ctx.hold(7000);
      ctx.mark('clip-end', { name: 'refresh' });
    },
  },
  {
    caption: 'Staff ask questions too. Abhimanyu rates the answer.',
    async run(ctx) {
      const { page, env } = ctx;
      await ctx.as('abhimanyu');
      ctx.mark('clip-start', { name: 'feedback' });
      await ctx.again(async () => {
        await ask(ctx, DOWNTIME);
        await answered(ctx);
      });
      assert.equal(await page.getByRole('tab', { name: 'SQL' }).count(), 0, 'an SQL tab for staff');
      await ctx.hold(3500);
      await ctx.click(page.getByRole('button', { name: 'Thumbs up' }));
      await page.getByText('Thanks for the feedback.').waitFor();
      await ctx.hold(1500);

      await ctx.as('admin');
      await ctx.caption('An admin sees every step the agent took.', 300);
      await page.goto(`${env.app}/settings/review`);
      await ctx.click(page.getByRole('combobox', { name: 'Rating' }));
      await ctx.click(page.getByRole('option', { name: 'Thumbs up' }));
      await ctx.click(page.getByRole('link', { name: DOWNTIME }).first());
      await page.getByRole('region', { name: 'Steps' }).waitFor();
      await ctx.hold(1500);
      await ctx.point(page.getByRole('region', { name: 'Steps' }), 2500);
      await ctx.point(page.getByRole('region', { name: 'Queries' }), 3000);

      await ctx.caption('A good answer becomes an example the agent follows next time.', 300);
      await ctx.click(page.getByRole('button', { name: 'Promote to verified example' }));
      await ctx.hold(3500);
      await ctx.click(page.getByRole('button', { name: 'Save example' }));
      await page.getByText('Added to').waitFor();
      await ctx.hold(2500);
      ctx.mark('clip-end', { name: 'feedback' });
      await ctx.caption('Every query you saw passed the same checks.', 3500);
    },
  },
];
