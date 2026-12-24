"""Administration of a private offline memory installation."""
import argparse
import json
from mcp_memory.db import MemoryDB


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('diagnostics')
    backup = sub.add_parser('backup')
    backup.add_argument('destination')
    generate = sub.add_parser('generate-integrations')
    generate.add_argument('--output', required=True)
    generate.add_argument('--source-root')
    generate.add_argument('--python')
    sub.add_parser('reindex-vectors')
    daemon_parser = sub.add_parser('ipc-daemon')
    daemon_parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args(argv)
    if args.action == 'generate-integrations':
        from mcp_memory.integrations import generate as generate_files
        result = generate_files(args.output, args.source_root, args.python)
    elif args.action == 'diagnostics':
        result = MemoryDB().diagnostics()
    elif args.action == 'backup':
        MemoryDB().backup(args.destination)
        result = {'backup': args.destination}
    elif args.action == 'ipc-daemon':
        import time
        from mcp_memory.ipc import IPCServer
        srv = IPCServer(port=args.port).start()
        print(f"MCP Memory IPC daemon started on port {srv.port}. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            srv.stop()
            print("IPC daemon stopped.")
        return 0
    else:
        from mcp_memory.embeddings import reindex_vectors
        result = {'indexed': reindex_vectors(MemoryDB())}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
