'use strict';

// systemd keeps the listening socket open while the standalone Next process restarts.
// The preload only claims this process's single activation descriptor, once, for PORT.
const net = require('node:net');
const fs = require('node:fs');

if (process.env.LISTEN_PID === String(process.pid)) {
  if (process.env.LISTEN_FDS !== '1') throw new Error('Web socket activation requires exactly one descriptor');
  const port = Number(process.env.PORT);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Web socket activation requires a valid PORT');
  if (!fs.fstatSync(3).isSocket()) throw new Error('Web activation descriptor 3 is not a socket');
  // A fork must not mistake the parent's activation environment for its own.
  delete process.env.LISTEN_PID;
  delete process.env.LISTEN_FDS;
  delete process.env.LISTEN_FDNAMES;
  const listen = net.Server.prototype.listen;
  net.Server.prototype.listen = function (...args) {
    const options = args[0];
    const requested = options && typeof options === 'object'
      ? (options.path === undefined && options.fd === undefined ? options.port : undefined) : options;
    if ((typeof requested === 'number' || typeof requested === 'string') && Number(requested) === port) {
      net.Server.prototype.listen = listen;
      // Match the socket unit: Node would otherwise reset uv_listen's backlog.
      const inherited = {fd: 3, backlog: 4096};
      const backlog = options && typeof options === 'object' ? options.backlog
        : args.find((value, index) => index > 0 && typeof value === 'number');
      if (backlog !== undefined) inherited.backlog = backlog;
      const callback = typeof args.at(-1) === 'function' ? args.at(-1) : undefined;
      return callback ? listen.call(this, inherited, callback) : listen.call(this, inherited);
    }
    return listen.apply(this, args);
  };
}
