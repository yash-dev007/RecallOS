"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronLeft, ChevronRight, Loader2, X } from "lucide-react";
import { api } from "@/lib/api";
import { relativeDue } from "@/lib/format";
import { Shell } from "@/components/Shell";
import { Button, Card, EmptyState, ErrorBanner, LoadingSpinner, Select } from "@/components/ui";

interface Node {
  id: string;
  name: string;
  evidence: string;
  mock: boolean;
  library?: boolean;
  book_id: string;
  book_title: string;
  page: number | null;
  next_review_at: string | null;
  repetitions: number;
}

interface Edge {
  id: string;
  source: string;
  target: string;
  relationship_type: string;
  explanation: string;
  evidence: {terms?: string[]; phrase?: string; library_phrase?: string};
  status: string;
}

interface GraphData {
  nodes: Node[];
  edges: Edge[];
}

function label(node: Node) {
  return node.evidence;
}

function connection(edge: Edge) {
  if (edge.evidence.library_phrase) return "Across books · " + edge.evidence.library_phrase;
  return edge.evidence.phrase ? "Shared phrase · “" + edge.evidence.phrase + "”"
    : "Shared names · " + edge.evidence.terms?.join(", ");
}

function Highlight({ text, words }: { text: string; words: string[] }) {
  const wordsKey = words.join("\u0000");
  const pattern = useMemo(
    () => (words.length
      ? new RegExp("(" + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi")
      : null),
    [wordsKey], // eslint-disable-line react-hooks/exhaustive-deps
  );
  if (!pattern) return text;
  return text.split(pattern).map((part, i) => i % 2
    ? <mark key={i} className="rounded bg-amber-100 px-0.5 text-amber-950">{part}</mark>
    : part);
}

function Source({ node }: { node: Node }) {
  return <span className="block text-xs font-semibold">{node.book_title}{node.page && " · p. " + node.page}</span>;
}

function KnowledgeSkeleton() {
  return (
    <div aria-hidden="true" className="mt-4 space-y-5">
      <div className="study-card">
        <div className="flex flex-wrap items-center gap-3">
          <div className="skeleton h-[46px] w-full rounded-xl sm:w-80" />
          <div className="ml-auto flex items-center gap-2">
            <div className="skeleton h-10 w-10 rounded-full" />
            <div className="skeleton h-[46px] w-32 rounded-xl" />
            <div className="skeleton h-10 w-10 rounded-full" />
          </div>
        </div>
        <div className="graph-map">
          <div className="rounded-2xl bg-forest p-6">
            <div className="skeleton-inverse h-3.5 w-32 rounded-full" />
            <div className="skeleton-inverse mt-5 h-6 w-4/5 rounded-lg" />
            <div className="skeleton-inverse mt-2 h-6 w-3/5 rounded-lg" />
            <div className="skeleton-inverse mt-6 h-4 w-28 rounded-full" />
          </div>
          <div className="branches">
            {[0, 1, 2].map((i) => (
              <div key={i} className="rounded-xl border border-forest/15 bg-white p-4 shadow-sm">
                <div className="skeleton mb-2 h-3.5 w-28 rounded-full" />
                <div className="skeleton mb-2 h-4 w-4/5 rounded-lg" />
                <div className="skeleton h-3.5 w-32 rounded-full" />
              </div>
            ))}
          </div>
        </div>
        <div className="skeleton mb-2 h-4 w-64 max-w-full rounded-full" />
        <div className="skeleton h-4 w-80 max-w-full rounded-full" />
      </div>
      <div className="study-card">
        <div className="skeleton h-6 w-48 rounded-lg" />
        <div className="skeleton mt-3 h-4 w-2/3 rounded-full" />
      </div>
    </div>
  );
}

export default function KnowledgePage() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);

  const graph = useQuery<GraphData>({
    queryKey: ["knowledge"],
    queryFn: () => api.get<GraphData>("/api/v1/knowledge-graph"),
  });

  const propose = useMutation({
    mutationFn: () => api.post("/api/v1/knowledge-graph/propose"),
    onSuccess: () => {
      setSelected(null);
      return queryClient.invalidateQueries({ queryKey: ["knowledge"] });
    },
  });

  const patch = useMutation({
    mutationFn: (args: { id: string; status: string }) =>
      api.patch(`/api/v1/knowledge-graph/relationships/${args.id}`, { status: args.status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["knowledge"] }),
  });

  // All derived graph state memoized: prev/next clicks re-render constantly.
  const { nodes, byId, books, current, book, index, related, matches, pending } =
    useMemo(() => {
      const nodes = graph.data?.nodes ?? [];
      const edges = graph.data?.edges ?? [];
  const byId = new Map(nodes.map(n => [n.id, n]));
  const books = new Map(nodes.map(n => [n.book_id, n.book_title]));
  const firstLink = edges.find(e => e.evidence.library_phrase) ?? edges.filter(e => Array.isArray(e.evidence.terms))
    .sort((a, b) => (b.evidence.terms?.length ?? 0) - (a.evidence.terms?.length ?? 0))[0];
  const current = (selected && byId.get(selected)) || (firstLink && byId.get(firstLink.source))
    || nodes.find(n => n.page && n.page > 2) || nodes[0];
  const unique = new Map<string, Node>();
  for (const n of nodes) {
    if (n.book_id !== current?.book_id) continue;
    const key = n.page + "|" + n.evidence;
    if (!unique.has(key) || n === current) unique.set(key, n);
  }
  const book = Array.from(unique.values())
    .sort((a, b) => (a.page ?? 0) - (b.page ?? 0));
  const index = book.indexOf(current);
  const related = new Map<Node, string>();
  const matches = new Map<Node, string[]>();
  for (const edge of edges) {
    const other = edge.source === current?.id ? edge.target : edge.target === current?.id ? edge.source : null;
    const node = other && byId.get(other);
    if (node) {
      related.set(node, (edge.status === "accepted" ? "Saved · " : "") + connection(edge));
      matches.set(node, edge.evidence.phrase ? [edge.evidence.phrase] : edge.evidence.terms ?? []);
    }
  }
  const nearby = related.size ? [] : book.filter(n => n !== current && n.page && current.page && label(n) !== label(current))
    .sort((a, b) => Math.abs(a.page! - current.page!) - Math.abs(b.page! - current.page!));
  const seen = new Set([current && label(current), ...Array.from(related.keys(), label)]);
  for (const node of nearby) {
    if (related.size >= 3) break;
    if (related.has(node) || seen.has(label(node))) continue;
    seen.add(label(node));
    related.set(node, node.page === current.page ? "Same page" : node.page! < current.page! ? "Earlier in this book" : "Later in this book");
  }
      const pending = edges.filter(e => e.status === "proposed" && byId.has(e.source) && byId.has(e.target));
      return { nodes, byId, books, current, book, index, related, matches, pending };
    }, [graph.data, selected]);

  return (
    <Shell>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Knowledge <em>Graph</em></h1>
          <p className="mt-1 max-w-2xl text-sm text-charcoal/70">
            Find shared names and phrases across your books. Open either page to compare the context.
          </p>
        </div>
        <Button variant="secondary" onClick={() => propose.mutate()} disabled={propose.isPending}>
          {propose.isPending && <Loader2 size={16} className="animate-spin" aria-hidden />}
          Propose connections
        </Button>
      </div>

      {graph.isError && (
        <div className="mt-4">
          <ErrorBanner message="Could not load your knowledge graph." />
        </div>
      )}
      {(propose.isError || patch.isError) && (
        <div className="mt-4">
          <ErrorBanner message="Could not update connections. Please try again." />
        </div>
      )}

      {graph.isLoading && (
        <div className="mt-6">
          <LoadingSpinner label="Loading your knowledge graph…" />
          <KnowledgeSkeleton />
        </div>
      )}

      {graph.data && nodes.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No concepts yet">
            Choose Propose connections to compare names across uploaded books, or take a <a href="/learn" className="underline">Brain Test</a> to add passages.
          </EmptyState>
        </div>
      ) : graph.data ? (
        <div className="mt-6 space-y-5">
          <Card>
            <div className="flex flex-wrap items-center gap-3">
              <Select kind="book" className="w-full sm:w-80" aria-label="Choose a book"
                value={current.book_id} onChange={e => setSelected(nodes.find(n => n.book_id === e.target.value)!.id)}>
                {Array.from(books, ([id, title]) => <option key={id} value={id}>{title}</option>)}
              </Select>
              <div className="ml-auto flex min-w-0 items-center gap-2">
                <button className="rounded-full bg-sage-soft p-2" aria-label="Previous idea"
                  onClick={() => setSelected(book[(index + book.length - 1) % book.length].id)}><ChevronLeft size={18} /></button>
                <Select kind="counter" aria-label="Explore a concept" className="w-32"
                  compactValue={`${index + 1} of ${book.length}`}
                  value={current.id} onChange={e => setSelected(e.target.value)}>
                  {book.map((n, i) => <option key={n.id} value={n.id}>
                    {i + 1}. {label(n)}
                  </option>)}
                </Select>
                <button className="rounded-full bg-sage-soft p-2" aria-label="Next idea"
                  onClick={() => setSelected(book[(index + 1) % book.length].id)}><ChevronRight size={18} /></button>
              </div>
            </div>
            <div className="graph-map">
              <article className="rounded-2xl bg-forest p-6 text-white shadow-md" aria-live="polite">
                <Source node={current} />
                <p className="my-4 text-xl font-medium leading-snug">
                  <Highlight text={label(current)} words={Array.from(new Set(Array.from(matches.values()).flat()))} />
                </p>
                {!current.mock && !current.library && <p className="mb-4 text-sm">{current.name}</p>}
                <a className="mr-4 inline-block text-sm font-semibold underline underline-offset-4"
                  target="_blank" rel="noopener" href={`/reader/${current.book_id}?page=${current.page}`}>Read page {current.page} ↗</a>
                <span className="text-xs text-white/85">{current.library ? "Library match" : current.next_review_at ? "Review " + relativeDue(current.next_review_at) : "Awaiting first review"}</span>
              </article>
              <div className="branches">
                {Array.from(related, ([node, reason]) => (
                  <button key={node.id} onClick={() => setSelected(node.id)}
                    className="block w-full rounded-xl border border-forest/15 bg-white p-4 text-left shadow-sm hover:border-forest focus-visible:outline-forest">
                    <span className="mb-2 block text-xs font-semibold text-forest">{reason}</span>
                    <span className="mb-2 block text-[15px] font-medium leading-snug"><Highlight text={label(node)} words={matches.get(node) ?? []} /></span>
                    <Source node={node} />
                  </button>
                ))}
                {!related.size && <p>Take another Brain Test to add a passage to this map.</p>}
              </div>
            </div>
            <p className="mb-2 text-sm font-medium text-forest">{matches.size ? "Shared wording in the original passages" : "Nearby passages in page order · No saved or proposed match here"}</p>
            <p className="text-sm text-charcoal/70">Select a passage to explore it. A word match alone does not establish a factual relationship.</p>
          </Card>
          <Card>
            <h3 className="font-semibold">Proposed connections ({pending.length})</h3>
            {!pending.length && <p className="mt-2 text-sm text-charcoal/70">
              {propose.isSuccess ? "No new matches found in these passages." : "Use Propose connections to look for shared terms in your source passages."}
            </p>}
            {pending.slice(0, 25).map(e => (
              <div key={e.id} className="mt-4 border-t border-forest/10 pt-4">
                <p className="font-medium text-forest">{connection(e)}</p>
                <div className="my-3 grid gap-3 md:grid-cols-2">
                  {[byId.get(e.source)!, byId.get(e.target)!].map(n => (
                    <button key={n.id} onClick={() => setSelected(n.id)} className="rounded-xl bg-sage-soft p-4 text-left text-sm">
                      <Source node={n} /><span className="mt-2 block">{label(n)}</span>
                    </button>
                  ))}
                </div>
                <div className="flex gap-2">
                  <Button disabled={patch.isPending} onClick={() => patch.mutate({id: e.id, status: "accepted"})}><Check size={16} /> Accept</Button>
                  <Button variant="secondary" disabled={patch.isPending} onClick={() => patch.mutate({id: e.id, status: "rejected"})}><X size={16} /> Reject</Button>
                </div>
              </div>
            ))}
            {pending.length > 25 && (
              <p className="mt-4 text-sm text-charcoal/70">
                Showing 25 of {pending.length} proposed connections. Accept or reject some to see the rest.
              </p>
            )}
          </Card>
        </div>
      ) : null}
    </Shell>
  );
}
