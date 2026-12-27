import {forward} from "../forward";

export function POST(request: Request) {
  return forward(request, "/agent/session");
}
