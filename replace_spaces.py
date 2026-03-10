import sys
import os

def main():
    if len(sys.argv) != 2:
        print("用法: python replace_spaces.py <文件名>")
        print("示例: python replace_spaces.py test.txt")
        sys.exit(1)
    
    filename = sys.argv[1]
    
    if not os.path.exists(filename):
        print(f"错误: 文件 '{filename}' 不存在")
        sys.exit(1)
    
    # 读取原文件
    with open(filename, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 双空格替换为回车符
    new_content = content.replace(' 　　', '\n')
    
    # 生成新文件名：原文件名 + new
    name, ext = os.path.splitext(filename)
    new_filename = f"{name}new{ext}"
    
    # 写入新文件
    with open(new_filename, 'w', encoding='utf-8') as f:
        f.write(new_content)
    
    print(f"完成！已保存为: {new_filename}")

if __name__ == "__main__":
    main()
