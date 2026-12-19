from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
import re
import sys
import tempfile
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class VPN:
    def __init__(self, *urls: str) -> None:
        """pre set"""
        self.url: tuple[str, ...] = urls
        self.request_timeout: tuple[int, int] = (5, 10)
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0"
            ),
        }

    def _create_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(self.headers)
        retry = Retry(
            total=2,
            backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=('GET',),
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        return session

    def _decode_response(self, res: requests.Response, fileName: str) -> str:
        encoding = res.encoding
        if not encoding or encoding.lower() == 'iso-8859-1':
            if fileName.endswith(('.json', '.yaml', '.yml')):
                res.encoding = 'utf-8'
            else:
                res.encoding = res.apparent_encoding or 'utf-8'
        return res.text

    def _validate_content(self, content: str, fileName: str, url: str) -> None:
        stripped = content.lstrip()
        if not stripped:
            raise ValueError(f'响应内容为空，跳过写入：{url}')

        head = stripped[:512].lower()
        if head.startswith('<!doctype html') or head.startswith('<html'):
            raise ValueError(f'响应疑似 HTML 错误页，跳过写入：{url}')

        if fileName.endswith('.json'):
            json.loads(stripped)

    def _atomic_write(self, targetPath: str, content: str) -> None:
        directory = os.path.dirname(targetPath)
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.tmp_', suffix='.part')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(content)
            os.replace(tmp_path, targetPath)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    def _fetch_one(self, original_url: str, filePath: str) -> bool:
        url = self.updataUrl(original_url)
        try:
            fileName = self._build_filename(url)
            targetPath = os.path.join(filePath, fileName)
            with self._create_session() as session:
                res = session.get(url, timeout=self.request_timeout)
                res.raise_for_status()
                declared_encoding = res.encoding
                restext = self._decode_response(res, fileName)
                print(f'[{fileName}] 响应编码：{declared_encoding}，使用编码：{res.encoding}')

            self._validate_content(restext, fileName, url)
            self._atomic_write(targetPath, restext)
            print(f' {fileName} 更新完成')
            return True
        except requests.exceptions.Timeout:
            print(f'请求超时，已跳过：{url}')
        except requests.exceptions.RequestException as e:
            print(f'请求失败，已跳过：{url}，错误：{e}')
        except Exception as e:
            print(f'处理失败，已跳过：{url}，错误：{e}')
        return False

    def look_for(self) -> tuple[int, int]:
        """look context"""
        success_count = 0
        failure_count = 0
        fileDir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        filePath = os.path.join(fileDir, 'free')
        os.makedirs(filePath, exist_ok=True)

        if not self.url:
            return 0, 0

        target_names: dict[str, str] = {}
        for original_url in self.url:
            name = self._build_filename(self.updataUrl(original_url))
            if name in target_names:
                raise ValueError(f'订阅输出文件名冲突：{name}（{target_names[name]} 与 {original_url}）')
            target_names[name] = original_url

        max_workers = min(4, len(self.url))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(self._fetch_one, original_url, filePath) for original_url in self.url]
            for future in as_completed(futures):
                if future.result():
                    success_count += 1
                else:
                    failure_count += 1

        print(f'本次更新完成，成功 {success_count} 个，失败 {failure_count} 个')
        return success_count, failure_count

    def preLook(self, restext: str) -> None:
        """print result"""
        try:
            print(restext)
        except UnicodeEncodeError as e:
            print(restext.encode('utf-8'))
            print(f'出错：{e}')

    def _build_filename(self, url: str) -> str:
        """Build a stable output filename from a subscription URL."""
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.netloc:
            raise ValueError(f'无法从 URL 推导文件名：{url}')

        host = re.sub(r'\.[^.]+$', '', parsed.netloc)
        host = re.sub(r'(?:^www\.)|\.github$', '', host)
        host = re.sub(r'\.', '_', host)

        base_name = os.path.basename(parsed.path)
        stem, ext = os.path.splitext(base_name)
        if not host or not ext:
            raise ValueError(f'无法从 URL 推导文件名：{url}')

        prefix = re.sub(r'(?:^|-)\d{8}$', '', stem)
        if prefix:
            return f'{host}_{prefix}{ext}'
        return f'{host}{ext}'

    def updataUrl(self, url: str) -> str:
        """return data"""
        now = datetime.now(timezone.utc)
        yearData = now.strftime('%Y')
        monthData = now.strftime('%m')
        timeData = now.strftime('%Y%m%d')
        newUrl = re.sub(r'/\d{4}/\d{1,2}/', f'/{yearData}/{monthData}/', url)
        newUrl = re.sub(r'([/-])\d{8}(?=\.[^./]+$)', fr'\g<1>{timeData}', newUrl)
        return newUrl


a = VPN(
    # V2ray免费节点
    'https://node.freeclashnode.com/uploads/2026/12/1-20261219.txt',
    'https://node.freeclashnode.com/uploads/2026/12/3-20261219.txt',
    'https://node.freeclashnode.com/uploads/2026/12/4-20261219.txt',
    # Clash免费节点
    'https://node.freeclashnode.com/uploads/2026/12/2-20261219.yaml',
    'https://node.freeclashnode.com/uploads/2026/12/4-20261219.yaml',
    # Sing-Box免费节点
    'https://node.freeclashnode.com/uploads/2026/12/20261219.json',
)

if __name__ == '__main__':
    success_count, _ = a.look_for()
    if success_count == 0:
        sys.exit('所有订阅地址均更新失败，终止后续提交流程。')
