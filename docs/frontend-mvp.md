# EventHub frontend MVP

## 1. Mục đích và phạm vi

Frontend MVP là giao diện tiếng Việt dành cho người dùng cuối của EventHub. Mục tiêu là trình diễn
trực quan các luồng REST API đã có: đăng ký, đăng nhập, khám phá sự kiện, tạo/chỉnh sửa/phát hành sự
kiện, đặt vé, giữ chỗ có thời hạn và hủy vé. Frontend không bổ sung quy tắc nghiệp vụ hoặc endpoint
mới.

Giao diện được phục vụ cùng nguồn với FastAPI tại:

```text
http://127.0.0.1:8000/app/
```

Không cần Node.js, npm, CDN hoặc bước build frontend.

## 2. Kiến trúc

```text
frontend/
├── index.html          Semantic HTML và các vùng giao diện
└── assets/
    ├── styles.css      Theme, responsive layout và accessibility states
    ├── api.js          Fetch client, error envelope và Authorization header
    ├── auth.js         Phiên đăng nhập và sessionStorage
    ├── ui.js           DOM helpers, formatter, badge, loading và toast
    └── app.js          Điều phối view và các workflow API
```

Frontend là presentation adapter. Mọi kiểm tra quyền, trạng thái sự kiện, giới hạn vé, tồn kho và
transaction vẫn do backend quyết định.

## 3. FastAPI phục vụ frontend

`app/main.py` mount duy nhất thư mục `frontend` bằng `StaticFiles` tại `/app`. Đường dẫn thư mục được
resolve từ vị trí source, không phụ thuộc thư mục hiện tại của terminal. Middleware cho phép GET và
HEAD dưới `/app`, trong khi chính sách xác thực của `/api/...` không thay đổi.

Static mount không xuất hiện trong OpenAPI; API có 20 operation nghiệp vụ và 2 operation vận hành
(`/ready`, `/metrics`). Không cần CORS vì
HTML, JavaScript và API cùng origin. Docker image copy đúng thư mục `frontend`, không chia sẻ phần
còn lại của repository.

## 4. Khởi động bằng Windows Command Prompt

Mở `cmd.exe`:

```cmd
cd /d E:\University\Semester_7\SA\KTPM
scripts\run-dev.cmd
```

Sau đó mở:

```text
Frontend: http://127.0.0.1:8000/app/
Swagger:  http://127.0.0.1:8000/docs
Health:   http://127.0.0.1:8000/health
```

Nhấn `Ctrl+C` để dừng Uvicorn. Dừng PostgreSQL nhưng giữ volume phát triển bằng:

```cmd
docker compose down
```

## 5. Workflow USER

1. Đăng ký với vai trò **Người tham dự** hoặc đăng nhập.
2. Tìm sự kiện theo từ khóa, thành phố, danh mục; chọn cách sắp xếp và chuyển trang.
3. Mở chi tiết sự kiện `PUBLISHED`, nhập số lượng 1–10 rồi chọn **Đặt vé ngay** để giữ luồng direct
   booking hiện có, hoặc **Giữ chỗ 10 phút**.
4. Với giữ chỗ, mở **Vé của tôi** để xem trạng thái server, thời hạn và đồng hồ đếm ngược hỗ trợ;
   chọn xác nhận để tạo booking hoặc hủy để hoàn tồn kho.
5. Sau xác nhận, card giữ chỗ hiển thị mã booking và danh sách **Vé đã xác nhận** được tải lại. Sau
   mọi mutation, inventory sự kiện và trạng thái giữ chỗ được đọc lại từ API.
6. Hủy booking `CONFIRMED`; danh sách và tồn kho sự kiện được tải lại.

Frontend dùng validation HTML và khóa nút trong lúc request chạy để phản hồi sớm, nhưng kết quả
backend luôn là quyết định cuối cùng. Đồng hồ phía client không tự đổi trạng thái reservation và
không khóa nút xác nhận chỉ vì đồng hồ thiết bị đã tới `expires_at`; request xác nhận vẫn được gửi
để server quyết định reservation còn hiệu lực hay đã hết hạn.

## 6. Workflow ORGANIZER

1. Đăng ký với vai trò **Nhà tổ chức** hoặc đăng nhập.
2. Tạo sự kiện; API trả về bản nháp `DRAFT`.
3. Bảng **Sự kiện của tôi** gọi `GET /api/events/mine` và hiển thị toàn bộ sự kiện thuộc tài khoản.
4. Lọc theo trạng thái, chuyển trang, làm mới hoặc mở chi tiết sự kiện.
5. Chọn **Chỉnh sửa** trên một `DRAFT`; dialog tải dữ liệu mới nhất, cho sửa các trường sự kiện và
   gửi `PATCH /api/events/{id}` chỉ với những giá trị đã thay đổi.
6. Phát hành bản nháp đủ điều kiện, hủy sự kiện hợp lệ, hoặc xóa bản nháp hợp lệ; danh sách được
   tải lại sau mỗi thao tác.

Frontend không lưu danh sách event ID trong trình duyệt. Owner ID được backend lấy từ JWT, không lấy
từ query hoặc trạng thái phía client. Nút chỉnh sửa chỉ xuất hiện trên `DRAFT`; backend vẫn là nơi
quyết định cuối cùng nếu trạng thái thay đổi đồng thời.

Khi worker nền đổi event sang `COMPLETED`, dashboard organizer hiển thị nhãn **Đã kết thúc** và có
thể lọc theo trạng thái này. Card không hiện nút sửa/phát hành/huỷ; detail vẫn đọc được. Catalogue
công khai tự loại event và form đặt vé không còn xuất hiện vì frontend luôn render từ status API.

## 7. Xác thực và token

- JWT chỉ được lưu trong `sessionStorage`, không dùng `localStorage`.
- Token không xuất hiện trong URL, DOM, log hoặc thông báo.
- `Authorization: Bearer ...` chỉ được thêm cho request bảo vệ.
- Tải trang lại gọi `/api/auth/me` để khôi phục người dùng.
- Lỗi xác thực ở request bảo vệ sẽ xóa token, xóa UI bảo vệ và đưa người dùng về đăng nhập.
- Đăng xuất xóa token và dữ liệu giao diện gắn với tài khoản.
- Public registration chỉ hiển thị `USER` và `ORGANIZER`; không hiển thị `ADMIN`.
- Do API chưa có endpoint liệt kê reservation, frontend lưu tối đa 20 reservation ID theo user trong
  `sessionStorage` để khôi phục trong đúng phiên/tab. Đây không phải JWT và không được mô tả là lịch
  sử đầy đủ; mỗi ID luôn được đọc lại qua API có kiểm tra owner.

## 8. Xử lý lỗi

`api.js` chuẩn hóa lỗi mạng và các trạng thái `401`, `403`, `404`, `409`, `422`, `429`, `5xx`. Mã và
mô tả backend được chuyển thành thông báo tiếng Việt, đồng thời giữ phần chi tiết hữu ích. Với
`429`, frontend đọc `Retry-After`, báo thời gian chờ và yêu cầu người dùng tự thử lại; không tự gửi
lại mutation không idempotent. Form hiển thị lỗi inline, tác vụ toàn cục dùng live-region toast.
Toàn bộ nút mutation liên quan bị khóa trong lúc request chạy để tránh gửi trùng.

## 9. Accessibility và responsive

- Semantic landmarks, heading hierarchy, label hiển thị cho mọi input và skip link.
- Điều hướng, tab, form, dialog và action dùng button/link thật, hỗ trợ bàn phím.
- Focus state rõ ràng; loading/status/error có `aria-live` hoặc `aria-busy` phù hợp.
- Màu trạng thái luôn đi cùng nhãn chữ, không truyền ý nghĩa chỉ bằng màu.
- Layout chuyển từ ba cột sang hai/một cột trên màn hình nhỏ.
- Dùng system font và tôn trọng `prefers-reduced-motion`.
- Dữ liệu API được gắn bằng `textContent`/DOM node, không inject HTML không tin cậy.

## 10. Test

Chạy quality gate không PostgreSQL:

```cmd
cd /d E:\University\Semester_7\SA\KTPM
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -ra
```

Chạy toàn bộ suite và bắt buộc các concurrency test trên database disposable:

```cmd
scripts\run-tests.cmd --with-db --junitxml=test-results.xml --cov=app --cov-report=term-missing --cov-report=xml --cov-fail-under=95
```

Test delivery kiểm tra HTML shell, MIME type của CSS/JavaScript, route API/docs, traversal, asset
404, số operation OpenAPI, boundary USER, endpoint/state của reservation, session-only recovery và
xử lý `Retry-After`. Test integration reservation hiện có tiếp tục kiểm tra ownership, xác nhận tạo
booking, hủy/hoàn tồn kho và hết hạn.

## 11. Giới hạn do API hiện tại

- Không có API chuyển sự kiện sang `COMPLETED`.
- Không có danh sách/search booking toàn hệ thống cho `ADMIN`.
- Không có endpoint liệt kê reservation của USER. Vì vậy phần **Giữ chỗ gần đây** chỉ khôi phục các
  ID được tạo trong phiên trình duyệt hiện tại, tối đa 20 mục; xóa dữ liệu phiên hoặc đổi thiết bị sẽ
  không thể khôi phục danh sách này từ frontend.
- Danh mục chỉ trả sự kiện đã phát hành và chưa kết thúc; draft/cancelled không hiển thị công khai.
- API không khai báo đơn vị tiền tệ, nên giao diện hiển thị số tiền đúng dữ liệu mà không tự gắn mã
  tiền tệ.

## 12. Tính năng hoãn rõ ràng

Thanh toán, QR, thông báo, realtime/WebSocket, refresh token, HttpOnly cookie, upload ảnh, frontend
framework, Node build pipeline, async SQLAlchemy và cache/Redis đều nằm ngoài phạm vi hiện tại.

## 13. Flow trình bày đề xuất

1. Mở `/app/`, thử tìm kiếm và responsive mobile width.
2. Đăng ký `ORGANIZER`, chỉ ra thông tin `/me` ở header.
3. Tạo draft và chỉ ra sự kiện tự xuất hiện trong **Sự kiện của tôi**, không cần nhập ID.
4. Mở **Chỉnh sửa**, đổi tiêu đề/địa điểm, lưu và quan sát card được tải lại.
5. Lọc trạng thái `DRAFT`, phát hành sự kiện và xác nhận nút chỉnh sửa biến mất.
6. Đăng xuất; đăng ký `USER` và xác nhận không có control tổ chức.
7. Mở event, giữ hai vé và chỉ ra inventory giảm; mở **Vé của tôi** để xem thời hạn server.
8. Xác nhận giữ chỗ, xem booking vừa xuất hiện và hủy booking nếu cần; tạo thêm giữ chỗ rồi hủy để
   thấy inventory phục hồi.
9. Đặt vé trực tiếp để chứng minh workflow cũ vẫn hoạt động.
10. Thử mật khẩu sai để minh họa lỗi inline; đăng xuất để xác nhận UI bảo vệ được xóa.
