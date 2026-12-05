import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { useScreenParams } from "../../../experience/Navigation";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { ak12 as t } from "../../../i18n/ak12";
import {
  Button,
  ButtonGroup,
  Card,
  Checkbox,
  Input,
  PageHeader,
  Textarea,
} from "../../../ui/primitives";
import { result } from "../request";
import { key } from "../forms";
import { pendingIdeas } from "../model";
import { t as ideas } from "../copy";
import Admission from "./Admission";
import AgendaItem from "./AgendaItem";
import { LaunchById } from "./Launch";
import Protocol from "./Protocol";
import {
  committeeKey,
  committeePath,
  inputInstant,
  localDate,
  meetingDate,
  state,
  ticket,
  type Action,
  type Schema,
} from "./model";
import {
  Load,
  MutatingForm,
  SaveStatus,
  ScheduleForm,
  useCommitteeMutation,
} from "./shared";
import "./committee.css";

type Go = (path: string) => void;
type Meeting = Schema["MeetingView"];

export default function Committee({ go, canReadIdeas = false }: { go: Go; canReadIdeas?: boolean }) {
  const params = useScreenParams();
  const launch = params.get("launch");
  const item = params.get("item"),
    meeting = params.get("meeting"),
    caseId = params.get("case");
  if (caseId) return <Admission key={caseId} ideaId={caseId} go={go} />;
  if (launch) return <LaunchById key={launch} id={launch} go={go} focus={params.get("milestone")} />;
  if (item) return <AgendaItem key={item} id={item} go={go} launchTab={params.get("itemTab") === "launch"} />;
  if (meeting && params.has("protocol")) {
    const revision = Number(params.get("protocol")) || undefined;
    return (
      <Protocol
        key={`${meeting}:${revision ?? "current"}`}
        id={meeting}
        revision={revision}
        go={go}
      />
    );
  }
  if (meeting) return <MeetingScreen key={meeting} id={meeting} go={go} />;
  return <CommitteeList go={go} canReadIdeas={canReadIdeas} />;
}

function CommitteeList({ go, canReadIdeas }: { go: Go; canReadIdeas: boolean }) {
  const funnel = useQuery({
    queryKey: [...key, "", "all", 0],
    queryFn: ({ signal }) => result(api.GET("/v3/new-products", { signal })),
    enabled: canReadIdeas,
    staleTime: 60_000,
  });
  const meetings = useQuery({
    queryKey: [...committeeKey, "meetings"],
    queryFn: () => result(api.GET("/v3/assortment-committee/meetings")),
  });
  const eligible = useQuery({
    queryKey: [...committeeKey, "eligible"],
    queryFn: () => result(api.GET("/v3/assortment-committee/eligible")),
    enabled: meetings.data?.can_review_intake === true,
  });
  const intake = useQuery({
    queryKey: [...committeeKey, "intake"],
    queryFn: () => result(api.GET("/v3/assortment-committee/intake")),
    enabled: meetings.data?.can_review_intake === true,
  });
  const [showForm, setShowForm] = useState(false);
  const create = useCommitteeMutation(
    (starts_at: string) =>
      result(
        api.POST("/v3/assortment-committee/meetings", {
          body: { ...ticket(0), starts_at },
        }),
      ),
    (meeting) => go(committeePath({ meeting: meeting.id })),
  );
  const data = meetings.data;
  const upcoming =
    data?.items
      .filter((row) => !["closed", "cancelled"].includes(row.state))
      .reverse() ?? [];
  const past =
    data?.items.filter((row) => ["closed", "cancelled"].includes(row.state)) ??
    [];
  return (
    <div className="stack dashboard-gap">
      <PageHeader
        level={2}
        title={t.title}
        subtitle={
          data?.can_review_intake && !data.policy_saved ? t.noPolicy : ""
        }
        action={
          data?.can_create ? (
            <Button
              variant="primary"
              onClick={() => setShowForm((value) => !value)}
            >
              {t.extraordinary}
            </Button>
          ) : undefined
        }
      />
      <Load
        pending={meetings.isPending}
        error={meetings.error}
        retry={meetings.refetch}
      />
      {funnel.data && <p><strong>{ideas.decision}</strong> · {pendingIdeas(funnel.data.stages)}</p>}
      {data && (
        <ScreenLayout page="new-products:committee">
          {showForm && (
            <ScreenBlock
              id="committee-new"
              title={t.extraordinary}
              defaultWidth="full"
            >
              <Card title={t.extraordinary}>
                <div className="ak12-stack">
                  <ScheduleForm
                    zone={data.timezone}
                    initial={new Date(Date.now() + 3_600_000).toISOString()}
                    submit={create.mutate}
                    pending={create.isPending}
                    text={t.create}
                  />
                  <SaveStatus mutation={create} />
                </div>
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock
            id="committee-upcoming"
            title={t.upcoming}
            defaultWidth="full"
          >
            <MeetingList
              title={t.upcoming}
              meetings={upcoming}
              empty={t.emptyUpcoming}
              go={go}
            />
          </ScreenBlock>
          {data.can_review_intake && (
            <ScreenBlock
              id="committee-queue"
              title={t.queue}
              defaultWidth="full"
            >
              <CaseList
                title={t.queue}
                query={eligible}
                empty={t.emptyQueue}
                go={go}
              />
            </ScreenBlock>
          )}
          {data.can_review_intake && (
            <ScreenBlock
              id="committee-intake"
              title={t.intake}
              defaultWidth="full"
            >
              <CaseList
                title={t.intake}
                query={intake}
                empty={t.emptyIntake}
                go={go}
              />
            </ScreenBlock>
          )}
          <ScreenBlock id="committee-past" title={t.past} defaultWidth="full">
            <MeetingList
              title={t.past}
              meetings={past}
              empty={t.emptyPast}
              go={go}
            />
          </ScreenBlock>
        </ScreenLayout>
      )}
    </div>
  );
}

function CaseList({
  title,
  query,
  go,
  empty,
}: {
  title: string;
  query: {
    data?: Schema["QueueView"];
    isPending: boolean;
    error: unknown;
    refetch: () => unknown;
  };
  go: Go;
  empty: string;
}) {
  return (
    <Card title={title}>
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {query.data &&
        (query.data.items.length ? (
          <ul className="ak12-list">
            {query.data.items.map((row) => (
              <li key={row.idea_id}>
                <div>
                  <strong>{row.title}</strong>
                  <small className="muted">
                    {state(row.state)}
                    {row.changed ? ` · ${t.stale}` : ""}
                  </small>
                </div>
                <Button
                  onClick={() => go(committeePath({ case: row.idea_id }))}
                >
                  {t.open}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{empty}</p>
        ))}
    </Card>
  );
}

function MeetingList({
  title,
  meetings,
  go,
  empty,
}: {
  title: string;
  meetings: Meeting[];
  go: Go;
  empty: string;
}) {
  return (
    <Card title={title}>
      {meetings.length ? (
        <ul className="ak12-list">
          {meetings.map((meeting) => (
            <li key={meeting.id}>
              <div>
                <strong>
                  {meetingDate(meeting.starts_at)}
                </strong>
                <small className="muted">
                  {meeting.extraordinary
                    ? t.meetingType.extraordinary
                    : t.meetingType.regular}
                  {" · "}
                  {state(meeting.state)}
                  {" · "}
                  {t.agendaCount(meeting.agenda.length)}
                </small>
              </div>
              <ButtonGroup>
                <Button
                  onClick={() => go(committeePath({ meeting: meeting.id }))}
                >
                  {t.open}
                </Button>
                {meeting.protocol_revision && (
                  <Button
                    onClick={() =>
                      go(
                        committeePath({
                          meeting: meeting.id,
                          protocol: "latest",
                        }),
                      )
                    }
                  >
                    {t.protocolShort}
                  </Button>
                )}
              </ButtonGroup>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">{empty}</p>
      )}
    </Card>
  );
}

function MeetingScreen({ id, go }: { id: string; go: Go }) {
  const query = useQuery({
    queryKey: [...committeeKey, "meeting", id],
    queryFn: () =>
      result(
        api.GET("/v3/assortment-committee/meetings/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    refetchInterval: 10_000,
  });
  const meeting = query.data;
  return (
    <div className="stack dashboard-gap">
      <PageHeader
        title={t.meeting}
        level={2}
        subtitle={
          meeting
            ? `${meetingDate(meeting.starts_at)} · ${state(meeting.state)}`
            : ""
        }
        action={
          <Button onClick={() => go(committeePath())}>{t.backList}</Button>
        }
      />
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {meeting && (
        <ScreenLayout page="new-products:committee-meeting">
          <ScreenBlock
            id="committee-agenda"
            title={t.agenda}
            defaultWidth="full"
          >
            <Card title={t.agenda}>
              {meeting.agenda.length ? (
                <ul className="ak12-list">
                  {meeting.agenda.map((entry) => (
                    <li key={entry.id}>
                      <div>
                        <strong>{entry.title}</strong>
                        <small className="muted">
                          {entry.changed ? t.stale : state(entry.state)}
                          {entry.reason ? ` · ${entry.reason}` : ""}
                        </small>
                      </div>
                      {meeting.state !== "draft" && (
                        <Button
                          onClick={() =>
                            go(committeePath({ meeting: id, item: entry.id }))
                          }
                        >
                          {t.open}
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted">{t.emptyAgenda}</p>
              )}
            </Card>
          </ScreenBlock>
          <ScreenBlock
            id="committee-members"
            title={t.chairs}
            defaultWidth="full"
          >
            <Roster meeting={meeting} />
          </ScreenBlock>
          {meeting.can_manage && (
            <ScreenBlock
              id="committee-controls"
              title={t.actions}
              defaultWidth="full"
            >
              <MeetingControls meeting={meeting} go={go} />
            </ScreenBlock>
          )}
          {!meeting.can_manage && meeting.protocol_revision && (
            <ScreenBlock
              id="committee-protocol-link"
              title={t.protocol}
              defaultWidth="full"
            >
              <Card title={t.protocol}>
                <Button
                  onClick={() =>
                    go(committeePath({ meeting: id, protocol: "latest" }))
                  }
                >
                  {t.open}
                </Button>
              </Card>
            </ScreenBlock>
          )}
        </ScreenLayout>
      )}
    </div>
  );
}

export function Roster({ meeting }: { meeting: Meeting }) {
  const policy = meeting.policy;
  return (
    <Card title={t.chairs}>
      <div className="ak12-stack">
        {policy && (
          <p>
            {t.quorumHint(
              policy.quorum,
              meeting.members.filter((member) => member.voting).length,
              policy.require_head,
              policy.require_finance,
            )}
          </p>
        )}
        {meeting.members.length ? (
          <ul className="ak12-list">
            {meeting.members.map((member) => (
              <li key={member.id}>
                <div>
                  <strong>{member.name}</strong>
                  <small className="muted">
                    {[
                      member.chair ? t.chair : null,
                      member.voting ? t.voting : t.discussion,
                      member.substitute ? t.substitute : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noPolicy}</p>
        )}
        <p className="muted">
          {meeting.policy_version
            ? `${t.policyVersion} ${meeting.policy_version}`
            : t.noteMissing}
        </p>
      </div>
    </Card>
  );
}

const actionLabels: Record<Action, string> = {
  publish: t.publish,
  open: t.startVoting,
  close: t.closeMeeting,
  reschedule: t.reschedule,
  cancel: t.cancelMeeting,
  replace: t.replace,
  amend_protocol: t.amendment,
};

function MeetingControls({ meeting, go }: { meeting: Meeting; go: Go }) {
  const [editing, edit] = useState<Action | "agenda" | null>(null);
  const params = { path: { identity: meeting.id } };
  type Details = Pick<
    Schema["MeetingAction"],
    "action" | "starts_at" | "reason" | "replacements"
  >;
  const mutation = useCommitteeMutation(
    (change: Details) =>
      result(
        api.POST("/v3/assortment-committee/meetings/{identity}/actions", {
          params,
          body: { ...ticket(meeting.version), ...change },
        }),
      ),
    () => edit(null),
  );
  const actions: Action[] =
    meeting.state === "draft"
      ? ["publish", "reschedule", "replace", "cancel"]
      : meeting.state === "scheduled"
        ? ["open", "reschedule", "replace", "cancel"]
        : meeting.state === "open"
          ? [...(meeting.can_finalize ? ["close" as const] : []), "cancel"]
          : meeting.state === "closed" && meeting.can_finalize
            ? ["amend_protocol"]
            : [];
  return (
    <Card title={t.actions}>
      <div className="ak12-stack">
        <ButtonGroup>
          {actions.map((action) => (
            <Button
              key={action}
              variant={
                ["publish", "open", "close"].includes(action)
                  ? "primary"
                  : "secondary"
              }
              disabled={mutation.isPending}
              onClick={() => {
                if (
                  action === "publish" ||
                  action === "open" ||
                  action === "close"
                ) {
                  mutation.mutate({ action, reason: "" });
                } else {
                  edit(editing === action ? null : action);
                }
              }}
            >
              {actionLabels[action]}
            </Button>
          ))}
          {meeting.state === "draft" && (
            <Button
              onClick={() => edit(editing === "agenda" ? null : "agenda")}
            >
              {t.editAgenda}
            </Button>
          )}
          {meeting.protocol_revision && (
            <Button
              onClick={() =>
                go(committeePath({ meeting: meeting.id, protocol: "latest" }))
              }
            >
              {t.protocol}
            </Button>
          )}
        </ButtonGroup>
        <SaveStatus mutation={mutation} />
        {editing === "agenda" && (
          <AgendaEditor meeting={meeting} close={() => edit(null)} />
        )}
        {editing &&
          ["reschedule", "cancel", "amend_protocol", "replace"].includes(
            editing,
          ) &&
          editing !== "agenda" && (
            <MeetingDetails
              key={editing}
              action={editing}
              meeting={meeting}
              pending={mutation.isPending}
              submit={mutation.mutate}
            />
          )}
      </div>
    </Card>
  );
}

function MeetingDetails({
  action,
  meeting,
  pending,
  submit,
}: {
  action: Action;
  meeting: Meeting;
  pending: boolean;
  submit: (
    body: Pick<
      Schema["MeetingAction"],
      "action" | "reason" | "starts_at" | "replacements"
    >,
  ) => void;
}) {
  const [reason, setReason] = useState("");
  const [at, setAt] = useState(localDate(meeting.starts_at, meeting.timezone));
  const [replacements, setReplacements] = useState(meeting.replacements ?? []);
  const members =
    meeting.policy?.members?.filter((member) => member.deputy_id) ?? [];
  return (
    <MutatingForm
      pending={pending}
      text={actionLabels[action]}
      submit={() =>
        submit({
          action,
          reason,
          replacements: action === "replace" ? replacements : undefined,
          starts_at:
            action === "reschedule" ? inputInstant(at, meeting.timezone) : null,
        })
      }
    >
      {action === "reschedule" && (
        <Input
          label={t.meetingTime}
          type="datetime-local"
          value={at}
          required
          onChange={(event) => setAt(event.target.value)}
        />
      )}
      {action !== "replace" && (
        <Textarea
          label={t.reason}
          required
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      )}
      {action === "replace" &&
        (members.length ? (
          members.map((member, index) => (
            <Checkbox
              key={member.employee_id}
              label={
                meeting.members.find((entry) => entry.id === member.employee_id)
                  ?.name ?? t.seatNumber(index + 1)
              }
              showLabel
              checked={replacements.includes(member.employee_id)}
              onChange={(checked) =>
                setReplacements((rows) =>
                  checked
                    ? [...rows, member.employee_id]
                    : rows.filter((row) => row !== member.employee_id),
                )
              }
            />
          ))
        ) : (
          <p className="muted">{t.noDeputy}</p>
        ))}
    </MutatingForm>
  );
}

function AgendaEditor({
  meeting,
  close,
}: {
  meeting: Meeting;
  close: () => void;
}) {
  const [chosen, choose] = useState(meeting.agenda.map((item) => item.id));
  const query = useQuery({
    queryKey: [...committeeKey, "eligible"],
    queryFn: () => result(api.GET("/v3/assortment-committee/eligible")),
  });
  const save = useCommitteeMutation(
    (case_ids: string[]) =>
      result(
        api.POST("/v3/assortment-committee/meetings/{identity}/agenda", {
          params: { path: { identity: meeting.id } },
          body: { ...ticket(meeting.version), case_ids },
        }),
      ),
    close,
  );
  return (
    <>
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {query.data && (
        <MutatingForm
          pending={save.isPending}
          disabled={!chosen.length}
          submit={() => save.mutate(chosen)}
          secondary={
            <Button disabled={save.isPending} onClick={() => save.mutate([])}>
              {t.resetAgenda}
            </Button>
          }
        >
          {query.data.items.map((item) => (
            <Checkbox
              key={item.idea_id}
              label={item.title}
              showLabel
              checked={chosen.includes(item.case_id!)}
              onChange={(checked) =>
                choose((rows) =>
                  checked
                    ? [...rows, item.case_id!]
                    : rows.filter((row) => row !== item.case_id),
                )
              }
            />
          ))}
        </MutatingForm>
      )}
      <SaveStatus mutation={save} />
    </>
  );
}
