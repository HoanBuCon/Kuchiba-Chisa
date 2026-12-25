# R4: Bulkhead toàn cục và lấy checkpoint nguyên tử (AGT-012, AGT-008)

| Ngày | Người thực hiện | Nhánh | PR |
|---|---|---|---|
| 2026-12-03 | Claude (subagent) | `feat/r4-global-bulkhead` (tách từ `feat/r4-discord-mode`) | Chưa mở |

## Thay đổi

- Giới hạn lượt Agentic theo mọi process: cổng `IGlobalAgentSlots` (domain), adapter `RedisGlobalAgentSlots` và hai phương thức `acquire_lease`/`release_lease` trong `redis_service`. Mỗi lượt giữ một lease (id ngẫu nhiên) trong sorted set `chat:v2:agent-bulkhead:leases`, điểm là thời điểm hết hạn theo đồng hồ Redis. Script Lua gộp xoá lease hết hạn, đếm và thêm, nên cấp slot là nguyên tử. Lease sống 180 giây (lớn hơn trần deadline 120 giây), nên process sập không giữ slot mãi.
- Cấu hình `AGENT_MAX_CONCURRENT_TURNS_GLOBAL` (mặc định 0 = tắt, tối đa 1024).
- `AgentBulkhead.acquire()` (async): xin slot process trước, chỉ khi được mới xin slot toàn cục; toàn cục từ chối thì trả lại slot process, đếm `chisa.agent.bulkhead.rejections` với `outcome=global`, và lượt chạy Advanced như cũ (`agentic_busy` kèm notice). `release_lease()` trả cả hai. `try_acquire()`/`release()` đồng bộ của process giữ nguyên. `_enter_bulkhead` trong `chat_turns.py` chuyển sang async.
- Redis lỗi: ghi cảnh báo và chỉ dùng giới hạn process (fail open); lỗi khi trả lease chỉ cảnh báo, lease tự hết hạn.
- `RedisAgentCheckpointStore.take()` dùng `GETDEL` (`get_and_delete`) nên hai lời đáp đồng thời không cùng resume một checkpoint; `discard()` dùng một `DEL` và đọc số khoá bị xoá (`remove`). Redis 7 trong docker-compose, hỗ trợ `GETDEL`.

## Kiểm tra

- 12 test mới (`tests/unit/agent_tools/test_global_agent_bulkhead.py` và một test take đồng thời trong `test_agent_interrupt.py`), dùng fake, không cần Redis thật. Script Lua chưa được chạy trên Redis thật.
