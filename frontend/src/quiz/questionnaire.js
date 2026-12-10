export function toQuestionnaire(form) {
  return {
    education: form.education,
    city: form.city.trim(),
    restrictions: {
      online: form.online === 'yes',
      relocation: form.relocation === 'yes',
      budget: form.budgetMode === 'free' ? 0 : Number(form.budget),
      weekly_time: form.weeklyTime,
    },
    preparation: form.preparation,
    direction: form.mode === 'known'
      ? { mode: 'known', targets: form.targets, deadline: form.deadline || null }
      : { mode: 'explore', interests: form.interests },
    consent: { age: form.age, processing: form.processing, parent: form.age === 'minor' && form.parent === true },
  };
}

export function fromQuestionnaire(answers) {
  return {
    education: answers.education,
    city: answers.city,
    online: answers.restrictions.online ? 'yes' : 'no',
    relocation: answers.restrictions.relocation ? 'yes' : 'no',
    budgetMode: answers.restrictions.budget ? 'limit' : 'free',
    budget: answers.restrictions.budget || '',
    weeklyTime: answers.restrictions.weekly_time,
    preparation: answers.preparation,
    mode: answers.direction.mode,
    targets: answers.direction.targets,
    deadline: answers.direction.deadline,
    interests: answers.direction.interests,
    ...answers.consent,
  };
}

export function onboardingSelection(result) {
  return {
    onboarding_id: result.onboardingId ?? null,
    progress_by_route: result.selected ? { [result.selected]: result.progress[result.selected] ?? [] } : {},
  };
}

export function restorePlan(answers, plan, onboardingId = null) {
  const { routes, progress_by_route, selected_route_id, completed_steps } = plan;
  const progress = progress_by_route ?? (selected_route_id ? { [selected_route_id]: completed_steps } : {});
  const selected = routes.find(route => Object.hasOwn(progress, route.id))?.id ?? null;
  return { answers, routes, selected, progress, onboardingId };
}

export function updatePlan(answers, routes, previous, onboardingId) {
  const route = routes.find(item => item.id === previous?.selected);
  const selected = route?.id ?? null;
  const progress = {};
  if (route) {
    const previousSteps = previous.routes.find(item => item.id === selected).steps;
    progress[selected] = (previous.progress[selected] ?? []).flatMap(index => {
      const match = route.steps.findIndex(step => step.title === previousSteps[index].title && step.description === previousSteps[index].description);
      return match === -1 ? [] : [match];
    });
  }
  return { answers, routes, selected, progress, onboardingId };
}
