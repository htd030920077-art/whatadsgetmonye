# Bin Rewards

Website nhiệm vụ có thưởng dành cho điện thoại và máy tính. Giao diện tiếng Việt, ví ghi sổ USD, yêu cầu rút VND qua ngân hàng hoặc USDT BEP20 và trang quản trị.

## Trạng thái

Bản hiện tại chạy **thử nghiệm**. Ba nhiệm vụ mẫu cộng tổng 6 USD thử nghiệm. Mỗi tài khoản nhận mỗi nhiệm vụ một lần. Thanh toán chỉ được mô phỏng. Chưa kết nối ClixWall, ayeT hoặc dịch vụ gửi tiền. Tỷ giá 25.000 VND/USD và quy đổi 1 USD thành 1 USDT chỉ là giả định phục vụ thử nghiệm. Mức rút mẫu là 5 USD, phí mẫu bằng 0.

## Chạy dự án

Cần Python 3.12 trở lên. Dự án sử dụng thư viện chuẩn, không cần cài gói.

```bash
python server.py
```

Mở http://localhost:8000, đăng ký bằng email và mật khẩu ít nhất 10 ký tự. Nhấn nhiệm vụ để hoàn thành mô phỏng, mở ví và tạo yêu cầu rút.

Nếu mở bằng địa chỉ khác, đặt APP_ORIGIN đúng với địa chỉ hiển thị trong trình duyệt. Ví dụ khi truy cập từ điện thoại trong cùng mạng, đặt HOST=0.0.0.0 và APP_ORIGIN thành URL IP máy chủ. Chỉ chạy thử trên mạng tin cậy. Dùng HTTPS trước khi vận hành công khai.

## Tài khoản quản trị

Đặt ADMIN_EMAIL và ADMIN_PASSWORD trong môi trường trước khi khởi động. Mật khẩu quản trị tối thiểu 12 ký tự. Máy chủ tạo tài khoản nếu chưa có, hoặc cập nhật quyền và mật khẩu tài khoản trùng email khi khởi động.

```bash
export ADMIN_EMAIL='admin@example.com'
read -s -p 'Mật khẩu quản trị: ' ADMIN_PASSWORD
export ADMIN_PASSWORD
python server.py
```

Đăng nhập bằng tài khoản này, mở Quản trị. Bạn có thể từ chối và hoàn tiền hoặc đánh dấu lệnh mẫu đã xử lý kèm mã tham chiếu. Thao tác không gửi tiền ra ngoài. Sau lần tạo đầu có thể bỏ hai biến môi trường quản trị để tránh đặt lại mật khẩu mỗi lần khởi động.

## Cấu hình

`.env.example` liệt kê các biến môi trường. Chương trình không tự đọc file `.env`. Dữ liệu mặc định lưu trong `data/rewards.sqlite3`. Khi đổi đường dẫn bằng DATABASE_PATH, nên dùng đường dẫn tuyệt đối. Sao lưu SQLite bằng công cụ backup của SQLite khi máy chủ đang chạy.

APP_MODE=live dùng cơ sở dữ liệu riêng. Chế độ này ẩn nhiệm vụ mẫu và khóa rút tiền cho đến khi tích hợp thật. Chương trình từ chối dùng cùng cơ sở dữ liệu cho demo và live để số dư mẫu không trở thành tiền thật.

GitHub lưu mã nguồn. GitHub Pages không chạy được API Python hoặc cơ sở dữ liệu này. Khi triển khai cần máy chủ Python có ổ đĩa bền vững, một tiến trình ứng dụng, HTTPS reverse proxy và APP_ORIGIN trùng tên miền. Bản này dùng HTTP server chuẩn của Python phục vụ kiểm thử, cần thay lớp phục vụ HTTP bằng máy chủ ứng dụng phù hợp trước khi mở dịch vụ tiền thật.

## Tính nhất quán và bảo vệ

- Mật khẩu được băm PBKDF2 SHA-256 với salt riêng và 300.000 vòng.
- Cookie phiên HttpOnly, SameSite=Strict, tự thêm Secure khi APP_ORIGIN là HTTPS.
- API ghi yêu cầu JSON và Origin trùng APP_ORIGIN. Quyền quản trị được kiểm tra trên máy chủ.
- Giao dịch SQLite tuần tự hóa thao tác cộng thưởng, giữ tiền và hoàn tiền.
- Mã nhiệm vụ và khóa yêu cầu rút duy nhất giúp tránh cộng hoặc trừ tiền trùng.
- Lệnh đã xử lý không thể xử lý lại, số dư không âm.
- Giới hạn đăng nhập theo IP 30 lần mỗi 10 phút. Phải cấu hình nhận diện IP đáng tin cậy khi dùng reverse proxy.
- Không đưa mật khẩu, file dữ liệu, khóa API hoặc thông tin ví bí mật lên GitHub.

## Để vận hành thật

Cần tài khoản Publisher được duyệt, thông tin tích hợp chính thức và xác nhận điều kiện thưởng tiền mặt cho người dùng Việt Nam. Tích hợp callback có xác thực, ID giao dịch duy nhất, trạng thái chờ duyệt và giao dịch thu hồi thưởng. Chốt tỷ lệ chia, phí, tỷ giá và thời gian đối soát, đồng thời tích hợp nhà cung cấp chuyển VND/USDT với cơ chế đối soát giao dịch không rõ kết quả. Bổ sung xác minh email, đặt lại mật khẩu, thông tin đơn vị vận hành, liên hệ hỗ trợ, chính sách riêng tư và thời hạn lưu trữ trước khi thu thập dữ liệu thật.

## Kiểm tra

```bash
python -m unittest discover -s tests -v
```
