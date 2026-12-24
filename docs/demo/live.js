// Reads the live API as a visitor. The Demo role is read only, and its token lasts five minutes.
// Where there is no server, as on a plain file host, `available` turns false and the app uses its saved copy.
(function () {
  let token;
  const Live = window.Live = {
    available: true, last: null,
    async signIn() {
      const r = await fetch("/api/demo-token/", { method: "POST" });
      if (!r.ok) { Live.available = false; throw Error("No live API here"); }
      return (await r.json()).access;
    },
    async get(path) {
      const started = performance.now();
      for (const again of [true, false]) {
        const r = await fetch(path, { headers: { Authorization: `Bearer ${await (token ||= Live.signIn())}` } });
        if (r.status === 401 && again) { token = null; continue; }  // the token ran out, so get another
        if (!r.ok) throw Object.assign(Error(`${path} answered ${r.status}`), { status: r.status });
        const body = await r.json();
        Live.last = `Live from ${body.source.database}. GET ${path} took ${Math.round(performance.now() - started)} ms, ${body.source.milliseconds} ms of it reading the database.`;
        return body;
      }
    },
  };
})();
