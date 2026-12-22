'use strict';

const lanes = {
  ci: {
    marker: '<!-- main-ci-red -->',
    title: 'Main failed its checks after merge',
    notes: [
      'Native and Molecule checks run only after merge, so a merged pull request can be the cause.',
      'Deployments of an unverified commit are blocked. Every later push repeats the unverified checks.',
      'This issue closes after a successful `ci` run on main.',
    ],
    async isNewest({github, context}) {
      const branch = await github.rest.repos.getBranch({...context.repo, branch: 'main'});
      return branch.data.commit.sha === context.sha;
    },
  },
  'vpnd-macos': {
    marker: '<!-- vpnd-macos-red -->',
    title: 'vpnd failed its macOS checks',
    notes: [
      'The macOS checks run daily and after a merge that changes vpnd or its installer.',
      'They cover the vpnd command on a Mac and do not block deployments.',
      'This issue closes after a successful `vpnd-macos` run on main.',
    ],
    async isNewest({github, context, lane}) {
      const runs = await github.rest.actions.listWorkflowRuns({
        ...context.repo, workflow_id: `${lane}.yml`, branch: 'main', status: 'completed', per_page: 100,
      });
      return !runs.data.workflow_runs.some(run => run.id > context.runId && run.conclusion !== 'cancelled');
    },
  },
};

module.exports = async function notify({github, context, core, result, lane = 'ci'}) {
  const {marker, title, notes, isNewest} = lanes[lane];
  if (!await isNewest({github, context, lane})) {
    core.info(`A newer ${lane} run on main updates the alert.`);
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
      await github.rest.issues.createComment({...target, body: `The \`${lane}\` run on main passed at ${context.sha} ([run](${run})).`});
      await github.rest.issues.update({...target, state: 'closed', state_reason: 'completed'});
    }
    core.info(`The ${lane} run on main passed at ${context.sha}`);
    return;
  }

  const body = [
    marker, '',
    `The \`${lane}\` run on main ended with \`${result}\` at ${context.sha} ([run](${run})).`,
    '',
    ...notes,
  ].join('\n');
  if (issue) {
    await github.rest.issues.update({...context.repo, issue_number: issue.number, body});
  } else {
    await github.rest.issues.create({...context.repo, title, body, assignees: [context.repo.owner]});
  }
  core.warning(`The ${lane} run on main did not pass at ${context.sha}`);
};
