-- ============================================================
-- 智农宝 · 账号 / 好友 持久化层（托管云数据库 PostgreSQL）
--
-- 为什么这样设计：
--   1. 之前账号存在 WorkBuddy 沙箱内的 SQLite，容器每次重新发布都会重建，
--      注册的账号必然丢失。这里把账号搬到托管云数据库，发布不影响数据。
--   2. 所有表启用 RLS 且「不建任何策略」→ anon / authenticated 直接读写全部被拒；
--      唯一入口是 SECURITY DEFINER 函数 app_api()，用 token 换身份。
--   3. 密码永不出库：客户端用 PBKDF2 派生 verifier，库里只存 verifier 与 salt，
--      连 verifier 都读不到（表无 select 授权、无 select 策略）。
--   4. 好友必须对方同意：friend_request.status 从 pending 改成 accepted 才写 friendship。
-- ============================================================

create table if not exists app_user (
    id                bigint generated always as identity primary key,
    username          text not null,
    nickname          text,
    avatar_url        text,
    role              text not null default 'ROLE_USER',
    salt              text not null,
    verifier          text not null,
    security_question text,
    security_answer   text,
    banned            boolean not null default false,
    created_at        timestamptz not null default now()
);
create unique index if not exists app_user_lower_name_uidx on app_user (lower(username));

create table if not exists app_session (
    token      text primary key,
    user_id    bigint not null references app_user(id) on delete cascade,
    created_at timestamptz not null default now(),
    last_seen  timestamptz not null default now()
);
create index if not exists app_session_user_idx on app_session (user_id);

create table if not exists app_friend_request (
    id         bigint generated always as identity primary key,
    from_id    bigint not null references app_user(id) on delete cascade,
    to_id      bigint not null references app_user(id) on delete cascade,
    message    text,
    status     text not null default 'pending',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (from_id, to_id)
);
create index if not exists app_friend_request_to_idx on app_friend_request (to_id, status);

create table if not exists app_friendship (
    id         bigint generated always as identity primary key,
    user_id    bigint not null references app_user(id) on delete cascade,
    friend_id  bigint not null references app_user(id) on delete cascade,
    created_at timestamptz not null default now(),
    unique (user_id, friend_id)
);
create index if not exists app_friendship_user_idx on app_friendship (user_id);

alter table app_user           enable row level security;
alter table app_session        enable row level security;
alter table app_friend_request enable row level security;
alter table app_friendship     enable row level security;

-- 用户名片：只暴露公开字段，relation 由 me 决定
create or replace function app_user_card(p_uid bigint, p_me bigint default null)
returns jsonb
language sql
security definer
set search_path = public
as $$
  select jsonb_build_object(
    'userId', u.id,
    'uid', u.id,
    'id', u.id,
    'username', u.username,
    'nickname', coalesce(u.nickname, u.username),
    'avatar', u.avatar_url,
    'avatarUrl', u.avatar_url,
    'role', u.role,
    'friendCount', (select count(*) from app_friendship f where f.user_id = u.id),
    'createTime', to_char(u.created_at, 'YYYY-MM-DD HH24:MI:SS'),
    'online', exists(select 1 from app_session s
                      where s.user_id = u.id
                        and s.last_seen > now() - interval '60 seconds'),
    'relation', case
      when p_me is null then 'none'
      when p_me = u.id then 'self'
      when exists(select 1 from app_friendship f
                   where f.user_id = p_me and f.friend_id = u.id) then 'friend'
      when exists(select 1 from app_friend_request r
                   where r.from_id = p_me and r.to_id = u.id and r.status = 'pending') then 'pending_out'
      when exists(select 1 from app_friend_request r
                   where r.from_id = u.id and r.to_id = p_me and r.status = 'pending') then 'pending_in'
      else 'none' end
  )
  from app_user u where u.id = p_uid;
$$;

-- 唯一对外入口
create or replace function app_api(p_action text, p_payload jsonb default '{}'::jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_tok    text := nullif(btrim(coalesce(p_payload->>'token', '')), '');
  v_uname  text := nullif(btrim(coalesce(p_payload->>'username', '')), '');
  v_uid    bigint;
  v_row    app_user%rowtype;
  v_salt   text;
  v_res    jsonb;
  v_id     bigint;
  v_to     bigint;
  v_txt    text;
  v_bool   boolean;
  v_int    int;
  v_newtok text;
begin
  -- 1) token → 身份
  if v_tok is not null then
    select u.* into v_row
      from app_session s join app_user u on u.id = s.user_id
     where s.token = v_tok;
    if found then
      v_uid := v_row.id;
      update app_session set last_seen = now() where token = v_tok;
    end if;
  end if;

  -- 2) 动作分发
  if p_action = 'salt' then
    select u.salt into v_salt from app_user u where lower(u.username) = lower(v_uname);
    if v_salt is null then
      return jsonb_build_object('code', '404', 'msg', '用户不存在');
    end if;
    return jsonb_build_object('code', '200', 'data', jsonb_build_object('salt', v_salt));

  elsif p_action = 'register' then
    if v_uname is null or length(v_uname) < 2 or length(v_uname) > 20 then
      return jsonb_build_object('code', '400', 'msg', '用户名长度需在 2 到 20 个字符之间');
    end if;
    if coalesce(p_payload->>'verifier', '') = '' or coalesce(p_payload->>'salt', '') = '' then
      return jsonb_build_object('code', '400', 'msg', '注册参数不完整');
    end if;
    if exists(select 1 from app_user u where lower(u.username) = lower(v_uname)) then
      return jsonb_build_object('code', '400', 'msg', '用户名已存在，请换一个');
    end if;
    insert into app_user (username, nickname, salt, verifier)
    values (v_uname,
            coalesce(nullif(btrim(coalesce(p_payload->>'nickname', '')), ''), v_uname),
            p_payload->>'salt',
            p_payload->>'verifier')
    returning id into v_id;
    v_newtok := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
    insert into app_session (token, user_id) values (v_newtok, v_id);
    v_res := app_user_card(v_id, v_id);
    return jsonb_build_object('code', '200', 'msg', '注册成功',
      'data', v_res || jsonb_build_object('token', v_newtok));

  elsif p_action = 'login' then
    select u.* into v_row from app_user u where lower(u.username) = lower(v_uname);
    if not found then
      return jsonb_build_object('code', '401', 'msg', '用户名或密码错误');
    end if;
    if v_row.banned then
      return jsonb_build_object('code', '403', 'msg', '该账号已被停用，请联系管理员');
    end if;
    if v_row.verifier is distinct from (p_payload->>'verifier') then
      return jsonb_build_object('code', '401', 'msg', '用户名或密码错误');
    end if;
    v_newtok := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
    insert into app_session (token, user_id) values (v_newtok, v_row.id);
    return jsonb_build_object('code', '200', 'msg', '登录成功',
      'data', app_user_card(v_row.id, v_row.id) || jsonb_build_object('token', v_newtok));

  elsif p_action = 'logout' then
    if v_tok is not null then delete from app_session where token = v_tok; end if;
    return jsonb_build_object('code', '200', 'data', null);

  elsif p_action = 'me' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    return jsonb_build_object('code', '200', 'data', app_user_card(v_uid, v_uid));

  elsif p_action = 'heartbeat' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    return jsonb_build_object('code', '200', 'data', jsonb_build_object('ok', true));

  elsif p_action = 'update_profile' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    update app_user
       set nickname   = coalesce(nullif(btrim(coalesce(p_payload->>'nickname', '')), ''), nickname),
           avatar_url = coalesce(nullif(btrim(coalesce(p_payload->>'avatar_url', '')), ''), avatar_url)
     where id = v_uid;
    return jsonb_build_object('code', '200', 'msg', '资料已更新', 'data', app_user_card(v_uid, v_uid));

  elsif p_action = 'change_password' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    select u.* into v_row from app_user u where u.id = v_uid;
    if v_row.verifier is distinct from (p_payload->>'oldVerifier') then
      return jsonb_build_object('code', '401', 'msg', '原密码不正确');
    end if;
    if coalesce(p_payload->>'newVerifier', '') = '' then
      return jsonb_build_object('code', '400', 'msg', '新密码不能为空');
    end if;
    update app_user set verifier = p_payload->>'newVerifier',
                        salt = coalesce(nullif(p_payload->>'newSalt', ''), salt)
     where id = v_uid;
    return jsonb_build_object('code', '200', 'msg', '密码已更新', 'data', null);

  elsif p_action = 'security_set' then
    if coalesce(p_payload->>'question', '') = '' or coalesce(p_payload->>'answer', '') = '' then
      return jsonb_build_object('code', '400', 'msg', '问题和答案不能为空');
    end if;
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    update app_user
       set security_question = p_payload->>'question',
           security_answer   = md5(lower(btrim(p_payload->>'answer')))
     where id = v_uid;
    return jsonb_build_object('code', '200', 'msg', '密保已设置', 'data', null);

  elsif p_action = 'security_get' then
    select u.security_question into v_txt from app_user u where lower(u.username) = lower(v_uname);
    if v_txt is null then
      return jsonb_build_object('code', '400', 'msg', '该账号未设置安全问题，请联系管理员重置密码');
    end if;
    return jsonb_build_object('code', '200', 'data', jsonb_build_object('question', v_txt));

  elsif p_action = 'reset_by_answer' then
    select u.* into v_row from app_user u where lower(u.username) = lower(v_uname);
    if not found then return jsonb_build_object('code', '404', 'msg', '用户不存在'); end if;
    if v_row.security_answer is null
       or v_row.security_answer is distinct from md5(lower(btrim(coalesce(p_payload->>'answer', '')))) then
      return jsonb_build_object('code', '401', 'msg', '密保答案不正确');
    end if;
    if coalesce(p_payload->>'newVerifier', '') = '' then
      return jsonb_build_object('code', '400', 'msg', '新密码不能为空');
    end if;
    update app_user set verifier = p_payload->>'newVerifier',
                        salt = coalesce(nullif(p_payload->>'newSalt', ''), salt)
     where id = v_row.id;
    delete from app_session where user_id = v_row.id;
    return jsonb_build_object('code', '200', 'msg', '密码已重置，请用新密码登录', 'data', null);

  elsif p_action = 'stats' then
    return jsonb_build_object('code', '200', 'data', jsonb_build_object(
      'totalUsers', (select count(*) from app_user),
      'todayUsers', (select count(*) from app_user where created_at >= date_trunc('day', now())),
      'weekUsers',  (select count(*) from app_user where created_at >= now() - interval '7 days'),
      'onlineUsers', (select count(distinct s.user_id) from app_session s
                       where s.last_seen > now() - interval '60 seconds'),
      'friendPairs', (select count(distinct least(f.user_id, f.friend_id)::text
                                   || '-' || greatest(f.user_id, f.friend_id)::text)
                        from app_friendship f),
      'pendingIn', (select count(*) from app_friend_request r
                     where r.status = 'pending' and v_uid is not null and r.to_id = v_uid),
      'myFriends', (select count(*) from app_friendship f
                     where v_uid is not null and f.user_id = v_uid),
      'myId', v_uid
    ));

  elsif p_action = 'list_users' then
    v_int := least(greatest(coalesce((p_payload->>'limit')::int, 100), 1), 500);
    v_txt := nullif(btrim(coalesce(p_payload->>'keyword', '')), '');
    return jsonb_build_object('code', '200', 'data', coalesce((
      select jsonb_agg(app_user_card(u.id, v_uid) order by
             case when u.id = v_uid then 0 else 1 end,
             (select max(s.last_seen) from app_session s where s.user_id = u.id) desc nulls last,
             u.id)
        from (select * from app_user
               where v_txt is null
                  or username ilike '%' || v_txt || '%'
                  or coalesce(nickname, username) ilike '%' || v_txt || '%'
               order by id limit v_int) u
    ), '[]'::jsonb));

  elsif p_action = 'user_get' then
    v_id := nullif(coalesce(p_payload->>'userId', ''), '')::bigint;
    if v_id is not null then
      v_res := app_user_card(v_id, v_uid);
    else
      select u.id into v_id from app_user u where lower(u.username) = lower(v_uname);
      if v_id is null then return jsonb_build_object('code', '404', 'msg', '用户不存在'); end if;
      v_res := app_user_card(v_id, v_uid);
    end if;
    return jsonb_build_object('code', '200', 'data', v_res);

  elsif p_action = 'friend_request' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    v_to := nullif(coalesce(p_payload->>'toUserId', p_payload->>'toId', ''), '')::bigint;
    if v_to is null then
      select u.id into v_to from app_user u
       where lower(u.username) = lower(coalesce(p_payload->>'toUsername', ''));
    end if;
    if v_to is null then return jsonb_build_object('code', '404', 'msg', '对方账号不存在'); end if;
    if v_to = v_uid then return jsonb_build_object('code', '400', 'msg', '不能加自己为好友'); end if;
    if exists(select 1 from app_friendship f where f.user_id = v_uid and f.friend_id = v_to) then
      return jsonb_build_object('code', '400', 'msg', '你们已经是好友了');
    end if;
    -- 对方先申请过我 → 直接互加，避免两边互相等待
    select r.id into v_id from app_friend_request r
     where r.from_id = v_to and r.to_id = v_uid and r.status = 'pending' limit 1;
    if v_id is not null then
      update app_friend_request set status = 'accepted', updated_at = now() where id = v_id;
      insert into app_friendship (user_id, friend_id) values (v_uid, v_to)
        on conflict do nothing;
      insert into app_friendship (user_id, friend_id) values (v_to, v_uid)
        on conflict do nothing;
      return jsonb_build_object('code', '200', 'msg', '对方之前已申请过你，已直接成为好友',
        'data', jsonb_build_object('relation', 'friend'));
    end if;
    if exists(select 1 from app_friend_request r
               where r.from_id = v_uid and r.to_id = v_to and r.status = 'pending') then
      return jsonb_build_object('code', '400', 'msg', '已发送申请，等待对方同意');
    end if;
    insert into app_friend_request (from_id, to_id, message, status)
    values (v_uid, v_to, left(coalesce(p_payload->>'message', ''), 100), 'pending')
    on conflict (from_id, to_id)
      do update set message = excluded.message, status = 'pending', updated_at = now();
    return jsonb_build_object('code', '200', 'msg', '申请已发送，等待对方同意',
      'data', jsonb_build_object('relation', 'pending_out'));

  elsif p_action = 'requests_in' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    return jsonb_build_object('code', '200', 'data', coalesce((
      select jsonb_agg(jsonb_build_object(
        'requestId', r.id,
        'fromId', r.from_id,
        'username', u.username,
        'nickname', coalesce(u.nickname, u.username),
        'avatar', u.avatar_url,
        'message', r.message,
        'createTime', to_char(r.created_at, 'YYYY-MM-DD HH24:MI:SS'),
        'online', exists(select 1 from app_session s
                          where s.user_id = u.id
                            and s.last_seen > now() - interval '60 seconds')
      ) order by r.id desc)
      from app_friend_request r join app_user u on u.id = r.from_id
      where r.to_id = v_uid and r.status = 'pending'
    ), '[]'::jsonb));

  elsif p_action = 'requests_out' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    return jsonb_build_object('code', '200', 'data', coalesce((
      select jsonb_agg(jsonb_build_object(
        'requestId', r.id,
        'toId', r.to_id,
        'userId', r.to_id,
        'username', u.username,
        'nickname', coalesce(u.nickname, u.username),
        'createTime', to_char(r.created_at, 'YYYY-MM-DD HH24:MI:SS')
      ) order by r.id desc)
      from app_friend_request r join app_user u on u.id = r.to_id
      where r.from_id = v_uid and r.status = 'pending'
    ), '[]'::jsonb));

  elsif p_action = 'respond' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    v_id := nullif(coalesce(p_payload->>'requestId', ''), '')::bigint;
    v_bool := coalesce((p_payload->>'accept')::boolean, false);
    select r.from_id, r.to_id, r.status into v_to, v_id, v_txt
      from app_friend_request r
     where r.id = nullif(coalesce(p_payload->>'requestId', ''), '')::bigint
       and r.to_id = v_uid;
    if v_to is null then
      return jsonb_build_object('code', '404', 'msg', '申请不存在或已被处理');
    end if;
    if v_txt is distinct from 'pending' then
      return jsonb_build_object('code', '400', 'msg', '该申请已处理过');
    end if;
    update app_friend_request
       set status = case when v_bool then 'accepted' else 'rejected' end,
           updated_at = now()
     where id = nullif(coalesce(p_payload->>'requestId', ''), '')::bigint;
    if v_bool then
      insert into app_friendship (user_id, friend_id) values (v_uid, v_to)
        on conflict do nothing;
      insert into app_friendship (user_id, friend_id) values (v_to, v_uid)
        on conflict do nothing;
    end if;
    return jsonb_build_object('code', '200',
      'msg', case when v_bool then '已添加为好友' else '已拒绝该申请' end,
      'data', jsonb_build_object('relation', case when v_bool then 'friend' else 'none' end));

  elsif p_action = 'friends' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    return jsonb_build_object('code', '200', 'data', coalesce((
      select jsonb_agg(app_user_card(f.friend_id, v_uid) order by f.id desc)
      from app_friendship f where f.user_id = v_uid
    ), '[]'::jsonb));

  elsif p_action = 'remove' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    v_to := nullif(coalesce(p_payload->>'friendId', p_payload->>'userId', ''), '')::bigint;
    delete from app_friendship
     where (user_id = v_uid and friend_id = v_to)
        or (user_id = v_to and friend_id = v_uid);
    delete from app_friend_request
     where status = 'accepted'
       and ((from_id = v_uid and to_id = v_to) or (from_id = v_to and to_id = v_uid));
    return jsonb_build_object('code', '200', 'msg', '已删除好友', 'data', null);

  elsif p_action = 'admin_patch' then
    if v_uid is null then return jsonb_build_object('code', '401', 'msg', '请先登录'); end if;
    if not exists(select 1 from app_user u where u.id = v_uid and u.role = 'ROLE_ADMIN') then
      return jsonb_build_object('code', '403', 'msg', '仅管理员可操作');
    end if;
    v_id := nullif(coalesce(p_payload->>'userId', ''), '')::bigint;
    if p_payload ? 'banned' then
      update app_user set banned = (p_payload->>'banned')::boolean where id = v_id;
      if (p_payload->>'banned')::boolean then
        delete from app_session where user_id = v_id;
      end if;
    end if;
    if p_payload ? 'nickname' then
      update app_user set nickname = p_payload->>'nickname' where id = v_id;
    end if;
    return jsonb_build_object('code', '200', 'msg', '已更新', 'data', null);

  end if;

  return jsonb_build_object('code', '400', 'msg', '未知操作: ' || coalesce(p_action, ''));
end;
$$;

grant execute on function app_api(text, jsonb) to anon, authenticated;
grant execute on function app_user_card(bigint, bigint) to anon, authenticated;
