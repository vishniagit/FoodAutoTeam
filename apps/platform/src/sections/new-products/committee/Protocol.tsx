import { useQuery } from "@tanstack/react-query";
import { createPortal } from "react-dom";
import { api } from "../../../api/client";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { ak12 as t } from "../../../i18n/ak12";
import { date } from "../../../lib/format";
import { Button, ButtonGroup, Card, PageHeader } from "../../../ui/primitives";
import { result } from "../request";
import { Decision, Sources, Votes } from "./AgendaItem";
import {
  committeeKey,
  committeePath,
  meetingDate,
  state,
  type Schema,
} from "./model";
import { Load } from "./shared";

export default function Protocol({
  id,
  revision,
  go,
}: {
  id: string;
  revision?: number;
  go: (path: string) => void;
}) {
  const query = useQuery({
    queryKey: [...committeeKey, "protocol", id, revision],
    queryFn: () =>
      result(
        api.GET("/v3/assortment-committee/meetings/{identity}/protocol", {
          params: { path: { identity: id }, query: { revision } },
        }),
      ),
  });
  const protocol = query.data;
  const heading =
    protocol &&
    `${meetingDate(protocol.meeting.starts_at, protocol.meeting.timezone)} · ${t.protocolVersion} ${protocol.revision}`;
  return (
    <div className="stack dashboard-gap ak12-protocol">
      <PageHeader
        level={2}
        title={t.protocol}
        subtitle={heading || ""}
        action={
          <ButtonGroup>
            <Button onClick={() => go(committeePath({ meeting: id }))}>
              {t.backMeeting}
            </Button>
            {protocol && (
              <Button variant="primary" onClick={() => window.print()}>
                {t.print}
              </Button>
            )}
          </ButtonGroup>
        }
      />
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {protocol && (
        <>
          <ScreenLayout page="new-products:committee-protocol">
            <ScreenBlock
              id="committee-approval"
              title={t.protocolSigned}
              defaultWidth="full"
            >
              <Card title={t.protocolSigned}>
                <ProtocolDetails protocol={protocol} />
                {protocol.previous_revision && (
                  <div>
                    <Button
                      onClick={() =>
                        go(
                          committeePath({
                            meeting: id,
                            protocol: String(protocol.previous_revision),
                          }),
                        )
                      }
                    >
                      {t.previousProtocol}
                    </Button>
                  </div>
                )}
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-protocol-decisions"
              title={t.protocolDecisions}
              defaultWidth="full"
            >
              <Card title={t.protocolDecisions}>
                <div className="ak12-stack">
                  {protocol.items.map((item) => (
                    <section className="ak12-stack" key={item.id}>
                      <h3>{item.title}</h3>
                      <ProtocolEntry item={item} />
                      <div>
                        <Button
                          onClick={() =>
                            go(committeePath({ meeting: id, item: item.id }))
                          }
                        >
                          {t.openMaterial}
                        </Button>
                      </div>
                    </section>
                  ))}
                </div>
              </Card>
            </ScreenBlock>
          </ScreenLayout>
          {createPortal(
            <div className="ak12-preprint" role="document">
              <h1>{t.protocol}</h1>
              <p>{heading}</p>
              <ProtocolDetails protocol={protocol} />
              {protocol.items.map((item) => (
                <section key={item.id}>
                  <h2>{item.title}</h2>
                  <ProtocolEntry item={item} />
                  <p>
                    <a href={committeePath({ meeting: id, item: item.id })}>
                      {t.openMaterial}
                    </a>
                  </p>
                </section>
              ))}
            </div>,
            document.body,
          )}
        </>
      )}
    </div>
  );
}

function ProtocolDetails({ protocol }: { protocol: Schema["ProtocolView"] }) {
  const policy = protocol.meeting.policy;
  return (
    <div className="ak12-stack">
      <p>
        {protocol.author} · {date(protocol.approved_at)}
      </p>
      <p>
        {t.policyVersion} {protocol.meeting.policy_version}
      </p>
      {policy && (
        <p>
          {t.quorumHint(
            policy.quorum,
            protocol.meeting.members.filter((person) => person.voting).length,
            policy.require_head,
            policy.require_finance,
          )}
        </p>
      )}
      <ul className="ak12-list">
        {protocol.meeting.members.map((member) => (
          <li key={member.id}>
            <span>{member.name}</span>
            <span>
              {member.chair ? t.chair : member.voting ? t.voting : t.discussion}
            </span>
          </li>
        ))}
      </ul>
      {protocol.amendment && (
        <p>
          {t.correction}: {protocol.amendment}
        </p>
      )}
    </div>
  );
}

function ProtocolEntry({ item }: { item: Schema["ItemView"] }) {
  return (
    <div className="ak12-stack">
      <p>
        {state(item.state)} · {t.ideaVersion(item.idea_version)}
      </p>
      <p>
        {t.researchDate} {date(item.material.research_at)}
      </p>
      <Decision item={item} />
      <Votes item={item} />
      <Sources urls={item.material.sources} />
    </div>
  );
}
