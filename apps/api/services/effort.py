from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select
from ..effort_models import EffortBaseline,TaskEffort
from ..models import Task

BASIS = 'completed_task_active_minutes'


def baseline_dict(row):
    return {key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else
        getattr(row,key).isoformat() if key in ('period_start','period_end') else getattr(row,key)
        for key in ('id','type_code','role','period_start','period_end','minutes_per_task','sample_tasks','source_note','enabled','version')}


def baseline_for(db,task,worked_on):
    # One baseline per task, not per operation. Edits never recalculate historical snapshots.
    first=db.scalar(select(TaskEffort).where(TaskEffort.tenant_id==task.tenant_id,TaskEffort.task_id==task.id)
        .order_by(TaskEffort.created_at,TaskEffort.id).limit(1))
    if first is not None:return first.baseline_snapshot
    row=db.scalar(select(EffortBaseline).where(EffortBaseline.tenant_id==task.tenant_id,
        EffortBaseline.type_code==(task.type_code or task.source),EffortBaseline.role==task.role,
        EffortBaseline.period_end<worked_on,EffortBaseline.enabled.is_(True))
        .order_by(EffortBaseline.period_end.desc(),EffortBaseline.created_at.desc(),EffortBaseline.id).limit(1))
    return {**baseline_dict(row),'basis':BASIS} if row else None


def report(db,tenant,rows):
    tasks={task.id:task for task in db.scalars(select(Task).where(Task.tenant_id==tenant,Task.id.in_([r.task_id for r in rows])))}
    groups=defaultdict(list)
    for row in rows:groups[row.task_id].append(row)
    output=[];actual_total=Decimal(0);baseline_total=Decimal(0);comparable_actual=Decimal(0)
    for identity,measurements in sorted(groups.items()):
        actual=sum((row.minutes for row in measurements),Decimal(0));actual_total+=actual
        task=tasks.get(identity);baseline=measurements[0].baseline_snapshot
        complete=task is not None and task.status=='done' and any(row.final_for_task for row in measurements)
        consistent=all(row.type_code==measurements[0].type_code and row.role==measurements[0].role and
            row.baseline_snapshot==baseline for row in measurements)
        full=db.scalar(select(TaskEffort.id).where(TaskEffort.tenant_id==tenant,TaskEffort.task_id==identity,
            TaskEffort.status=='active',TaskEffort.id.not_in([row.id for row in measurements]))) is None
        comparable=bool(complete and consistent and full and baseline and baseline['basis']==BASIS and
            all(baseline['period_end']<row.worked_on.isoformat() for row in measurements))
        difference=None
        if comparable:
            expected=Decimal(baseline['minutes_per_task']);baseline_total+=expected;comparable_actual+=actual
            difference=format(expected-actual,'.2f')
        reason='Сопоставимый полный замер завершённой задачи' if comparable else (
            'Нет предшествующей базы аудита' if baseline is None else
            'Задача не завершена или полнота замера не подтверждена' if not complete else
            'Выборка включает не все операции задачи или основания различаются')
        output.append({'task_id':identity,'title':task.title if task else measurements[0].task_snapshot['title'],
            'role':measurements[0].role,'type_code':measurements[0].type_code,'operations':len(measurements),
            'actual_minutes':format(actual,'.2f'),'comparable':comparable,'difference_minutes':difference,'reason':reason,
            'baseline':baseline,'basis':BASIS})
    grouped={}
    for row in rows:
        key=(row.role,row.type_code)
        group=grouped.setdefault(key,{'role':row.role,'type_code':row.type_code,'actual':Decimal(0),
            'task_ids':set(),'operations':0,'comparable_tasks':0,'baseline':Decimal(0),'comparable_actual':Decimal(0)})
        group['actual']+=row.minutes;group['task_ids'].add(row.task_id);group['operations']+=1
    for task in output:
        if task['comparable']:
            group=grouped[(task['role'],task['type_code'])]
            group['comparable_tasks']+=1;group['baseline']+=Decimal(task['baseline']['minutes_per_task'])
            group['comparable_actual']+=Decimal(task['actual_minutes'])
    by_role_type=[{'role':value['role'],'type_code':value['type_code'],'measured_tasks':len(value['task_ids']),
        'operations':value['operations'],'actual_minutes':format(value['actual'],'.2f'),
        'comparable_tasks':value['comparable_tasks'],'comparable_baseline_minutes':format(value['baseline'],'.2f'),
        'difference_minutes':format(value['baseline']-value['comparable_actual'],'.2f') if value['comparable_tasks'] else None}
        for key,value in sorted(grouped.items())]
    return {'tasks':output,'by_role_type':by_role_type,'actual_minutes':format(actual_total,'.2f'),'comparable_tasks':sum(r['comparable'] for r in output),
        'comparable_actual_minutes':format(comparable_actual,'.2f'),'comparable_baseline_minutes':format(baseline_total,'.2f'),
        'difference_minutes':format(baseline_total-comparable_actual,'.2f') if any(r['comparable'] for r in output) else None,
        'basis':BASIS,'saved_labour_hours':None,
        'note':'Разница с вручную введённой базой аудита по одной завершённой задаче, а не доказательство причинного эффекта автоматизации. Отрицательная разница означает больше фактического времени. Полноту операций подтверждает исполнитель; нормативы планирования и открытые очереди не считаются экономией.'}
