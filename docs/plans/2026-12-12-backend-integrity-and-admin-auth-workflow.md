---
intent: 加固后台 API 的管理员授权、工作空间归属、视频唯一性、管理员初始化和同步事务行为。
success_criteria: PostgreSQL 测试验证角色授权、最后管理员保护、复合归属约束、BV冲突、管理员配置校验和同步冲突；Alembic往返迁移成功；前端生产构建成功；同步外部调用不持有行锁。
risk_level: high
auto_approve: false
worktree: false
dirty_worktree: allow
---

## Steps

- [x] **Step 1: 建立管理员测试身份**
action: 在 backend/test_api.py 为测试夹具增加显式管理员用户和登录辅助方法，并验证管理员身份只由持久化角色返回，不接受请求体字段设置。
loop: false
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_admin_role_source -v

gate: human

- [x] **Step 2: 写权限与数据归属失败测试**
action: 在 backend/test_api.py 增加普通用户访问 GET/POST/PUT /api/users 返回403、管理员可管理用户、最后启用管理员不能停用、同一空间BV关联另一个creator返回409，以及不同user的work_video与work_creator组合违反数据库约束的PostgreSQL测试。
loop: until Step 1 tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_user_admin_authorization test_api.DatabaseApiTests.test_last_admin_protection test_api.DatabaseApiTests.test_video_creator_conflict test_api.DatabaseApiTests.test_work_creator_owner_constraint -v

gate: human

- [x] **Step 3: 添加管理员字段与归属迁移**
action: 在 backend/app/models.py 为User增加is_admin非空布尔字段默认false，为WorkCreator添加(id,user_id)唯一约束，为WorkVideo添加(creator_id,user_id)复合外键；创建新的Alembic迁移将ADMIN_EMAIL匹配账号提升为管理员并添加约束，downgrade按依赖顺序撤销。
loop: until Step 2 tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_user_admin_authorization test_api.DatabaseApiTests.test_last_admin_protection test_api.DatabaseApiTests.test_video_creator_conflict test_api.DatabaseApiTests.test_work_creator_owner_constraint -v

gate: human

- [x] **Step 4: 写管理员配置验证测试**
action: 在 backend/test_api.py 增加bootstrap_admin配置邮箱缺失、格式错误、有效邮箱规范化和重复初始化幂等测试。
loop: false
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_admin_bootstrap_validation -v

gate: human

- [x] **Step 5: 实施管理员服务端授权**
action: 在 backend/app/auth.py 增加require_admin依赖；在backend/app/api/routes.py保护用户列表、新增、编辑路由；拒绝停用或降权最后一个启用管理员；在backend/app/schemas.py和models encode响应中显式支持is_admin但禁止客户端创建或修改该字段；前端按服务端角色隐藏用户管理菜单并处理403。
loop: until Step 2 authorization tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_user_admin_authorization test_api.DatabaseApiTests.test_last_admin_protection -v

gate: human

- [x] **Step 6: 统一管理员初始化校验**
action: 在backend/app/config.py和auth.py复用登录邮箱的格式及规范化规则；无效或缺少ADMIN_EMAIL/ADMIN_PASSWORD时按设计阻止应用启动；有效配置创建或校准唯一管理员，重复lifespan初始化不重复创建。
loop: until Step 4 tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_admin_bootstrap_validation -v

gate: human

- [x] **Step 7: 修正跨UP主BV归属处理**
action: 在backend/app/api/routes.py统一创建和导入视频的重复BV处理，同一creator返回既有资源，不同creator返回409；在work和benchmark空间分别测试归属冲突和并发重复导入。
loop: until Step 2 BV tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_video_creator_conflict test_api.DatabaseApiTests.test_concurrent_import_and_updates -v

gate: human

- [x] **Step 8: 缩短同步事务与锁持有时间**
action: 在backend/app/api/routes.py先读取账号ID、UID及version快照并结束读取事务，再调用B站外部接口；开始短写事务后锁定账号并比较version，任一上游请求失败或version冲突均不得写入视频或修改账号资料；对同步并发与失败回滚补测试。
loop: until sync concurrency and rollback tests pass
max_iterations: 3
verify: cd backend; .\.venv\Scripts\python.exe -m unittest test_api.DatabaseApiTests.test_bili_import_sync_shared_identity_and_failure_rollback test_api.DatabaseApiTests.test_sync_conflict_does_not_write -v

gate: human

- [x] **Step 9: 迁移、完整测试和前端构建**
action: 运行backend/test_api.py全部PostgreSQL集成测试，确认迁移upgrade/check/downgrade/upgrade通过；运行frontend pnpm build；检查同步路由的B站网络请求不在持有数据库事务/行锁的阶段。
loop: until all commands exit zero and the sync lock-order assertion passes
max_iterations: 3
verify:
  - type: shell
    command: cd backend; .\.venv\Scripts\python.exe -m unittest test_api -v
  - type: shell
    command: cd frontend; pnpm build
  - type: shell
    command: git diff --check

result: 2026-12-12 独立复核并完成。仅使用随机命名的PostgreSQL临时库，测试结束删除。
- backend执行 `.\.venv\Scripts\python.exe -m unittest test_api -v`，退出码0，原始摘要为 `Ran 27 tests in 18.386s`、`OK`、`PostgreSQL temporary database: Alembic upgrade/check/downgrade/upgrade succeeded`。
- frontend执行 `pnpm build`，退出码0，原始摘要为 `✓ 62 modules transformed.`、`✓ built in 254ms`，包含vue-tsc类型检查。
- 根目录执行 `git diff --check`，退出码0，仅输出LF转CRLF提示。
- `test_sync_network_transaction_and_lock_order`在work和benchmark空间运行真实请求session及SQL执行事件断言，profile、videos列表和详情外部请求时 `in_transaction()` 为false，行锁和事务咨询锁均在全部外部请求完成后获取，账号锁后的版本复核先于INSERT/UPDATE/DELETE。
- `test_sync_conflict_does_not_write`覆盖两个空间，在外部请求期间并发增加版本，返回409，资料和视频均不写入。
- 独立复核发现等待后仅按ID重载用户，未重新验证会话。新增两空间停用用户、撤销/过期/删除会话共8个场景，修复前8项均出现 `AssertionError: 200 != 401`。同步路由现复用 `current_user(request, db)`，修复后返回401且资料、版本、视频保持原状。
- 历史迁移回归现同时断言配置邮箱对应用户 `is_admin is True`、普通用户 `is_admin is False`，并验证旧视频保留及复合归属约束。
- 完整复跑曾发现管理员并发测试出现 `[200, 401] != [200, 409]`，原因为同一会话在另一个请求认证前被撤销。测试现通过写锁入口屏障保证两个请求均先完成认证，再竞争真实锁，最终完整复跑27项通过。
- 对照设计中的同步事务、版本校验、认证有效性及迁移既有数据要求复核，本步阻断项已修复。前端浏览器交互与生产环境部署未在本步执行。

gate: human
