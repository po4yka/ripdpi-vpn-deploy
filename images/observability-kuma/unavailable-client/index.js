"use strict";

function refuse() {
    throw new Error("This image does not include the client library for this monitor or notification type");
}

const unavailable = new Proxy(refuse, {
    apply: refuse,
    construct: refuse,
    get: (target, key) => (typeof key === "symbol" || key === "then" || key === "prototype" ? target[key] : unavailable),
});

module.exports = unavailable;
