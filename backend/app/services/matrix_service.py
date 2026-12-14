from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.models import MatrixGroup, WorkVideo, VideoTask, TaskLink
from app.schemas import TaskInput


def task_data(task):
    return TaskInput.model_validate({
        **{c.name: getattr(task, c.name) for c in task.__table__.columns
           if c.name not in ('id', 'version', 'created_at', 'updated_at', 'video_id')},
        'links': [{'label': l.label, 'url': l.url, 'code': l.code, 'position': l.position} for l in task.links],
    }).model_dump(mode='json')


async def rows(db, video):
    return list((await db.scalars(select(VideoTask).where(
        VideoTask.video_id == video.id).order_by(VideoTask.position, VideoTask.id))).all())


async def replace(db, video, values):
    for task in await rows(db, video):
        await db.delete(task)
    await db.flush()
    result = []
    for position, value in enumerate(values):
        value = dict(value)
        links = value.pop('links', [])
        value['position'] = position
        task = VideoTask(video_id=video.id, **value)
        task.links = [TaskLink(**link) for link in links]
        db.add(task)
        result.append(task)
    video.version += 1
    await db.flush()
    return result


async def members(db, group):
    return list((await db.scalars(select(WorkVideo).where(
        WorkVideo.matrix_group_id == group.id, WorkVideo.user_id == group.user_id)
        .order_by(WorkVideo.id).with_for_update())).all())


async def update_group_tasks(db, actor, video, payload):
    from app.api.routes import encode
    group = await db.scalar(select(MatrixGroup).where(
        MatrixGroup.id == video.matrix_group_id, MatrixGroup.user_id == actor.id).with_for_update())
    if not group:
        raise HTTPException(409, '视频组已发生变化，请刷新')
    current = await rows(db, video)
    if {t.id: t.version for t in current} != payload.task_versions:
        raise HTTPException(409, '任务版本冲突，请刷新')
    group.tasks = [t.model_dump(mode='json') for t in payload.tasks]
    group.version += 1
    result = []
    for member in await members(db, group):
        tasks = await replace(db, member, group.tasks)
        if member.id == video.id:
            result = tasks
    return {'video': encode(video), 'tasks': [encode(t) for t in result]}
