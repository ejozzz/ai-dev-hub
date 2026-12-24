import { helper } from "./util.js";

export function handleLogin(req) {
  const v = helper(req);
  return fetch("/api/login");
}
