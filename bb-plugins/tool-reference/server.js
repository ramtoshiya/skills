export default function plugin(bb) {
  bb.agents.configure(() => ({ tools: [], skills: ['tool-reference'] }));
}
