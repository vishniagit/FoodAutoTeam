import { guideSteps } from "../sections/settings/guide-content";
import {
  helpAddress,
  pictureSize,
  scenarioPictures,
  type Shot,
} from "./article";
import { articles } from "./articles";

const scenarioExceptions: Readonly<Record<string, string>> = {};

export function pictureIds(shot: Shot) {
  return shot.mobile ? [shot.id, shot.id + "-m"] : [shot.id];
}

export function helpCoverage(hasFile: (id: string) => boolean) {
  const expected: Shot[] = [];
  const missingOverviews: string[] = [];
  const missingScenarios: string[] = [];
  const exceptions: { id: string; reason: string }[] = [];
  const articleCounts: { href: string; pictures: number }[] = [];
  const isPresent = (id: string) => !!pictureSize(id) && hasFile(id);
  let scenarios = 0;
  for (const [section, article] of Object.entries(articles)) {
    let pictures = 0;
    for (const topic of article.topics ?? []) {
      if (topic.overview) expected.push(topic.overview);
      if (!topic.overview || !isPresent(topic.overview.id))
        missingOverviews.push(`${section}/${topic.id}`);
      else pictures++;
      for (const scenario of topic.scenarios) {
        scenarios++;
        const shots = scenarioPictures(scenario);
        expected.push(...shots);
        const published = shots.filter(({ id }) => isPresent(id));
        pictures += published.length;
        if (published.length) continue;
        const id = `${section}/${topic.id}/${scenario.id}`;
        const reason = scenarioExceptions[id]?.trim();
        if (!shots.length && reason) exceptions.push({ id, reason });
        else missingScenarios.push(id);
      }
    }
    articleCounts.push({ href: helpAddress(section), pictures });
  }
  for (const chapter of guideSteps) expected.push(...(chapter.shots ?? []));
  return {
    expected,
    missingOverviews,
    missingScenarios,
    missingPictures: expected
      .flatMap(pictureIds)
      .filter((id) => !isPresent(id)),
    exceptions,
    scenarios,
    articleCounts,
  };
}
