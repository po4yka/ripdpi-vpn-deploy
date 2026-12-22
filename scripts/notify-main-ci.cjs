'use strict';

const marker = '<!-- main-ci-red -->';
const title = 'Main failed its checks after merge';

module.exports = async function notify({github, context, core, result}) {
  const branch = await github.rest.repos.getBranch({...context.repo, branch: 'main'});
  if (branch.data.commit.sha !== context.sha) {
    core.info('Main advanced; the run of its newest commit updates the alert.');
    return;
  }
  const run = `${context.serverUrl}/${context.repo.owner}/${context.repo.repo}/actions/runs/${context.runId}`;
  const issues = await github.paginate(github.rest.issues.listForRepo, {
    ...context.repo, state: 'open', creator: 'github-actions[bot]', per_page: 100,
  });
  const issue = issues.find(item => !item.pull_request && item.title === title && item.body?.includes(marker));

  if (result === 'success') {
    if (issue) {
      const target = {...context.repo, issue_number: issue.number};
      await github.rest.issues.createComment({...target, body: `Main is verified again at ${context.sha} ([run](${run})).`});
      await github.rest.issues.update({...target, state: 'closed', state_reason: 'completed'});
    }
    core.info(`Main is verified at ${context.sha}`);
    return;
  }

  const body = [
    marker, '',
    `The \`ci\` run on main ended with \`${result}\` at ${context.sha} ([run](${run})).`,
    '',
    'Native, Molecule and macOS checks run only after merge, so a merged pull request can be the cause.',
    'Deployments of an unverified commit are blocked. Every later push repeats the unverified checks.',
    'This issue closes after a successful `ci` run on main.',
  ].join('\n');
  if (issue) {
    await github.rest.issues.update({...context.repo, issue_number: issue.number, body});
  } else {
    await github.rest.issues.create({...context.repo, title, body, assignees: [context.repo.owner]});
  }
  core.warning(`Main is not verified at ${context.sha}`);
};
