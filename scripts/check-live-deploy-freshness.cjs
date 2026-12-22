'use strict';

const LIMIT_DAYS = 10;
const LOOKBACK_DAYS = 45;
const DAY_MS = 24 * 60 * 60 * 1000;
const WORKFLOW = 'real-vps-deploy.yml';
const REQUIRED_JOB = 'deploy (debian13) / deploy';
const DEPLOY_STEP = 'Bootstrap, deploy, prove and destroy one owned node';
const marker = '<!-- live-deploy-freshness -->';
const title = 'Weekly live deploy has no recent evidence';

module.exports = async function check({github, context, core, now = Date.now()}) {
  const branch = context.payload.repository.default_branch;
  const listRuns = status => github.paginate(github.rest.actions.listWorkflowRuns, {
    ...context.repo, workflow_id: WORKFLOW, branch, status, per_page: 100,
    created: `>=${new Date(now - LOOKBACK_DAYS * DAY_MS).toISOString().slice(0, 10)}`,
  });
  const trusted = run => ['schedule', 'workflow_dispatch'].includes(run.event) && run.head_branch === branch;

  let last = null;
  for (const run of (await listRuns('success')).filter(trusted)) {
    const jobs = await github.paginate(github.rest.actions.listJobsForWorkflowRun, {
      ...context.repo, run_id: run.id, filter: 'latest', per_page: 100,
    });
    const job = jobs.find(item => item.name === REQUIRED_JOB && item.conclusion === 'success' &&
      item.steps?.some(step => step.name === DEPLOY_STEP && step.conclusion === 'success'));
    if (!job) continue;
    const completed = Date.parse(job.completed_at);
    if (!Number.isFinite(completed)) throw new Error(`Run ${run.id} has no valid completion time`);
    if (!last || completed > last.completed) last = {completed, url: run.html_url};
  }
  const stale = !last || now - last.completed > LIMIT_DAYS * DAY_MS;
  const evidence = last
    ? `Last completed live deploy: ${new Date(last.completed).toISOString()} ([run](${last.url})).`
    : `No completed live deploy in runs created in the last ${LOOKBACK_DAYS} days.`;

  const issues = await github.paginate(github.rest.issues.listForRepo, {
    ...context.repo, state: 'open', creator: 'github-actions[bot]', per_page: 100,
  });
  const issue = issues.find(item => !item.pull_request && item.title === title && item.body?.includes(marker));

  if (!stale) {
    if (issue) {
      const target = {...context.repo, issue_number: issue.number};
      await github.rest.issues.createComment({...target, body: evidence});
      await github.rest.issues.update({...target, state: 'closed', state_reason: 'completed'});
    }
    core.info(evidence);
    return;
  }

  const waiting = (await listRuns('waiting')).filter(trusted);
  const body = [
    marker, '',
    `The \`real-vps-deploy\` lane has no completed live deploy within the ${LIMIT_DAYS}-day limit.`,
    '',
    evidence,
    '',
    ...(waiting.length
      ? waiting.map(run => `- Waiting for approval since ${run.created_at}: [run](${run.html_url})`)
      : ['No run waits for approval; inspect the latest runs for a failure.']),
    '',
    'See `docs/how-to/ci-real-deploy.md` for approval and unattended schedule setup.',
    'This issue closes after a successful run that completes the deploy step on Debian 13.',
  ].join('\n');
  if (!issue) {
    await github.rest.issues.create({...context.repo, title, body, assignees: [context.repo.owner]});
  } else if (issue.body !== body) {
    await github.rest.issues.update({...context.repo, issue_number: issue.number, body});
  }
  core.setFailed(`Live deploy evidence is older than ${LIMIT_DAYS} days. ${evidence}`);
};
