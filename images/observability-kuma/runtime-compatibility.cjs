"use strict";

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { readFileSync, readdirSync } = require("node:fs");
const { createRequire } = require("node:module");
const app = createRequire("/app/package.json");
const { RedBeanNode } = app("redbean-node");
const knex = app("knex");
const Dialect = app("knex/lib/dialects/sqlite3/index.js");
const { RedisMonitorType } = app("./server/monitor-types/redis");

async function sqliteAndModels() {
    assert.throws(() => app.resolve("node-gyp"), { code: "MODULE_NOT_FOUND" });
    Dialect.prototype._driver = () => app("@louislam/sqlite3");
    const db = new RedBeanNode();
    db.setup(knex({ client: Dialect, connection: { filename: ":memory:" },
        useNullAsDefault: true, pool: { min: 1, max: 1 } }));
    try {
        db.autoloadModels("/app/server/model", "js");
        assert.equal(typeof db.modelList.monitor, "function");
        assert.equal(typeof db.modelList.user, "function");
        const row = db.dispense("security_probe");
        row.label = "native-sqlite-readback";
        const id = await db.store(row);
        assert.ok(id > 0);
        assert.equal((await db.load("security_probe", id)).label, "native-sqlite-readback");
        assert.equal((await db.knex.raw("PRAGMA quick_check"))[0].quick_check, "ok");
    } finally {
        await db.close();
    }
}

async function statusPageHtml() {
    const StatusPage = app("./server/model/status_page");
    StatusPage.getStatusPageData = async () => ({ probe: "</script><b>" });
    const html = await StatusPage.renderHTML(readFileSync("/app/dist/index.html", "utf8"),
        { title: "Probe <b>&", description: "**ready** text", slug: "probe", icon: "/probe.svg" });
    assert.match(html, /^<!DOCTYPE html><html/i);
    assert.match(html, /<title>Probe &lt;b&gt;&amp;<\/title>/);
    assert.match(html, /<meta property="og:description" content="ready text">/);
    assert.match(html, /<link rel="manifest" href="\/api\/status-page\/probe\/manifest\.json"/);
    assert.match(html, /<script id="preload-data"[^>]*>\s*window\.preloadData = \{'probe':'<\\\/script><b>'\};\s*<\/script>/);
    assert.match(html, /<div id="app"><\/div>/);
}

async function unavailableClients() {
    const { dependencies } = app("./package.json");
    const omitted = Object.keys(dependencies).filter((name) => dependencies[name] === "file:unavailable-client");
    assert.ok(omitted.length > 0);
    const refusal = /does not include the client library/;
    for (const name of omitted) {
        assert.throws(() => app(name).connect(), refusal);
        assert.throws(() => new (app(name).Client)(), refusal);
    }
    assert.throws(() => app("mysql2/promise").createConnection({}), refusal);
    await assert.rejects(new RedisMonitorType().check({ databaseConnectionString: "redis://127.0.0.1:6379" }, {}), refusal);
}

function monitorAndNotificationTypes() {
    for (const directory of ["monitor-types", "notification-providers"]) {
        const root = `/app/server/${directory}`;
        for (const file of readdirSync(root).filter((name) => name.endsWith(".js"))) {
            assert.ok(app(`${root}/${file}`), file);
        }
    }
}

const watchdog = setTimeout(() => { console.error("Runtime compatibility deadline exceeded"); process.exit(1); }, 15000);
(async () => {
    try {
        const expat = execFileSync("/usr/bin/dpkg-query",
            ["-W", "-f=${Status} ${Version}", "libexpat1"], { encoding: "utf8" });
        assert.equal(expat, "install ok installed 2.5.0-1+deb12u6");
        const $ = app("cheerio").load('<main><p data-probe="ready">selector-ok</p></main>');
        assert.equal($('main:has(p[data-probe="ready"]) > p:first').text(), "selector-ok");
        await sqliteAndModels();
        await statusPageHtml();
        monitorAndNotificationTypes();
        await unavailableClients();
        console.log("Kuma HTML selection, status page rendering, SQLite readback, model loading, type loading and refused clients passed");
    } catch (error) {
        console.error(error);
        process.exitCode = 1;
    } finally {
        clearTimeout(watchdog);
    }
})();
