import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { ak3 } from "../../../i18n/ak3";
import { Tabs } from "../../../ui/ContentTabs";
import { LaunchById } from "./Launch";
import { ak12 as t } from "../../../i18n/ak12";
import { Button, Card, PageHeader } from "../../../ui/primitives";
import { result } from "../request";
import { committeeKey, committeePath, state, type Schema } from "./model";
import { Load } from "./shared";
import { Market, Economics, Forecast } from "./AgendaMaterial";
import { Ballot, ScoreCard } from "./AgendaScoring";
import { FinalizeForm, ItemActions, Decision, Votes } from "./AgendaDecision";

export type Item = Schema["ItemView"];

export type Choice = Schema["Vote"]["choice"];

export const choices = Object.keys(t.choices) as Choice[];

export const options = <T extends string>(labels: Record<T, string>) =>
  (Object.keys(labels) as T[]).map((value) => ({
    value,
    label: labels[value],
  }));

export default function AgendaItem({
  id,
  go,
  launchTab,
}: {
  id: string;
  go: (path: string) => void;
  launchTab: boolean;
}) {
  const query = useQuery({
    queryKey: [...committeeKey, "item", id],
    queryFn: () =>
      result(
        api.GET("/v3/assortment-committee/items/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    refetchInterval: 8000,
  });
  const item = query.data;
  const launchId = item?.decision?.launch_id;
  const tabs = launchId && (
    <Tabs value={launchTab ? "launch" : "materials"} label={ak3.launch}
      onChange={(value) => go(committeePath({ item: id, ...(value === "launch" ? { itemTab: value } : {}) }))}
      items={[{ value: "materials", label: ak3.materials }, { value: "launch", label: ak3.launch }]} />
  );
  return (
    <div className="stack dashboard-gap">
      <PageHeader
        title={item?.title ?? t.item}
        level={2}
        subtitle={item ? state(item.state) : ""}
        action={
          item ? (
            <Button
              onClick={() => go(committeePath({ meeting: item.meeting_id }))}
            >
              {t.backMeeting}
            </Button>
          ) : undefined
        }
      />
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {tabs}
      {launchId && launchTab && <LaunchById id={launchId} go={go} />}
      {item && !(launchId && launchTab) && (
        <>
          {item.changed && <p role="status">{t.stale}</p>}
          <ScreenLayout page="new-products:committee-item">
            {item.can_vote && (
              <ScreenBlock
                id="committee-ballot"
                title={t.ballot}
                defaultWidth="full"
              >
                <Card title={t.ballot}>
                  <Ballot item={item} />
                </Card>
              </ScreenBlock>
            )}
            {item.decision && (
              <ScreenBlock
                id="committee-decision"
                title={t.outcome}
                defaultWidth="full"
              >
                <Card title={t.outcome}>
                  <Decision item={item} allowVerification />
                </Card>
              </ScreenBlock>
            )}
            {item.can_finalize && (
              <ScreenBlock
                id="committee-finalize"
                title={t.outcome}
                defaultWidth="full"
              >
                <Card title={t.outcome}>
                  <FinalizeForm item={item} />
                </Card>
              </ScreenBlock>
            )}
            {item.can_manage && (
              <ScreenBlock
                id="committee-item-actions"
                title={t.agenda}
                defaultWidth="full"
              >
                <Card title={t.agenda}>
                  <ItemActions item={item} />
                </Card>
              </ScreenBlock>
            )}
            <ScreenBlock
              id="committee-market"
              title={t.market}
              defaultWidth="full"
            >
              <Card title={t.market}>
                <Market item={item} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-economics"
              title={t.economics}
              defaultWidth="full"
            >
              <Card title={t.economics}>
                <Economics material={item.material} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-forecast"
              title={t.forecast}
              defaultWidth="full"
            >
              <Card title={t.forecast}>
                <Forecast material={item.material} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-risks"
              title={t.risks}
              defaultWidth="full"
            >
              <Card title={t.risks}>
                <div className="ak12-stack">
                  {item.material.risks.length ? (
                    <ul>
                      {item.material.risks.map((risk, index) => (
                        <li key={index}>{risk}</li>
                      ))}
                    </ul>
                  ) : (
                    <p>{t.noteMissing}</p>
                  )}
                  {item.material.conflict_disclosure && (
                    <p>
                      {t.conflict}: {item.material.conflict_disclosure}
                    </p>
                  )}
                </div>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-cannibalization"
              title={t.cannibalization}
              defaultWidth="full"
            >
              <Card title={t.cannibalization}>
                <p>{item.material.cannibalization || t.noteMissing}</p>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-packaging"
              title={t.packaging}
              defaultWidth="full"
            >
              <Card title={t.packaging}>
                <p>{item.material.packaging || t.noteMissing}</p>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-suppliers"
              title={t.suppliers}
              defaultWidth="full"
            >
              <Card title={t.suppliers}>
                {item.material.shortlist ? <>
                  <p className="muted">Опубликованная версия {item.material.shortlist.revision}</p>
                  <ul className="ak12-list">{item.material.shortlist.entries.map(supplier =>
                    <li key={supplier.candidate_id}><div><strong>{supplier.name}</strong>
                      <p>{supplier.rationale}</p></div></li>)}</ul>
                </> : <p>Нет данных · к пункту повестки не привязан опубликованный список.</p>}
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-score"
              title={t.score}
              defaultWidth="full"
            >
              <Card title={t.score}>
                <ScoreCard item={item} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-votes"
              title={t.votes}
              defaultWidth="full"
            >
              <Card title={t.votes}>
                <Votes item={item} />
              </Card>
            </ScreenBlock>
            {item.can_vote && (
              <ScreenBlock
                id="committee-to-vote"
                title={t.ballot}
                defaultWidth="full"
              >
                <Card title={t.ballot}>
                  <Button
                    onClick={() =>
                      document
                        .querySelector("#committee-ballot-form")
                        ?.scrollIntoView({ block: "center" })
                    }
                  >
                    {t.backBallot}
                  </Button>
                </Card>
              </ScreenBlock>
            )}
          </ScreenLayout>
        </>
      )}
    </div>
  );
}

export { Sources, IRCosts } from "./AgendaMaterial";
export { Decision, Votes } from "./AgendaDecision";
