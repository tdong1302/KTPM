# Bàn giao giao diện và bản trình diễn EventHub

## Phạm vi

- Làm mới trang Khám phá. Thêm tìm kiếm từ banner và ảnh riêng cho 20 sự kiện trên danh mục và màn hình chi tiết.
- Thêm `scripts\run-showcase.cmd` để dựng SQLite tạm, nạp dữ liệu qua API và mở giao diện tại `http://127.0.0.1:8878/app/`. Bộ dữ liệu có 18 sự kiện công khai, một bản nháp và một sự kiện đã hủy, cùng các tình huống miễn phí, hết vé và vé cuối cùng.
- Các tệp thay đổi nằm trong frontend, README, hướng dẫn demo và ba tệp trình diễn dưới scripts. Không đổi API, schema, Alembic chain, dependency hay quy tắc tồn vé. SQLite của bản trình diễn độc lập với PostgreSQL của ứng dụng.

## Xác minh

| Kiểm tra | Kết quả |
| --- | --- |
| uv sync --frozen --extra dev | Đạt |
| uv run --frozen ruff format --check . và ruff check . | Đạt |
| scripts\run-tests.cmd --with-db với thư mục tạm riêng | 355/355, không skip |
| Docker Compose config --quiet | Đạt |
| Alembic heads, upgrade từ PostgreSQL trống và current | Một head 8d2fe144b7c0 |
| scripts\run-showcase.cmd từ SQLite trống | Tạo 20 sự kiện, API trả đúng 18 công khai và số vé theo fixture |
| Smoke API trên bản trình diễn | Đăng ký, giữ vé cuối, xác nhận, hủy booking và hoàn tồn vé về 1 |
| Ảnh và frontend | 20 tệp WebP khác nhau, 18 ảnh trên ba trang công khai, kiểm tra chi tiết Sky Tour và Red Bull |
| git diff --check | Đạt |

Danh mục ảnh mẫu dùng tên sự kiện để chọn ảnh. Sự kiện không có tên trong bộ mẫu hiển thị nền mặc định. Ảnh báo chí và ảnh được cung cấp được ghi nguồn trong frontend/assets/event-covers/CREDITS.md và dùng cho trình diễn. Bản SQLite tạm được tạo lại ở mỗi lần mở.

Bàn giao trên nhánh feature/eventhub-visual-refresh. Các thay đổi thuộc bản trình diễn được commit. Tệp HTML kiến trúc có từ trước nằm ngoài commit.


## Sửa tự động hoàn vé trong demo

- `scripts/showcase.py` chạy worker thu hồi có sẵn sau khi nạp dữ liệu. Worker dùng kết nối SQLite riêng và dừng cùng máy chủ.
- `docs/demo-guide.md` mô tả hành vi hết hạn của demo. Test `tests/integration/test_showcase.py` chạy qua điểm vào của lệnh demo, kiểm tra người mua thứ hai bị từ chối trong thời hạn giữ chỗ rồi lấy được vé sau khi worker hoàn kho.
- Bản sửa giới hạn ở trình diễn local. Kiểm tra tranh chấp tồn vé dùng PostgreSQL dùng một lần. API, dữ liệu mẫu và chuỗi migration giữ nguyên.
- `uv sync --frozen --extra dev`, Ruff format/check, Docker Compose config và `git diff --check` đạt. `scripts\run-tests.cmd --with-db` đạt 356/356, gồm 11 bài PostgreSQL concurrency. Alembic upgrade từ PostgreSQL trống và current xác nhận đúng head `8d2fe144b7c0`.
- `scripts\run-showcase.cmd` khởi động thành công. Kiểm tra HTTP trả 200 cho giao diện và 18 sự kiện công khai. Tệp HTML kiến trúc local có từ trước nằm ngoài commit.
