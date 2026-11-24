# Fixed x86-64 Linux guest probe. argv[1] is the enumerated stub's resource5.
.intel_syntax noprefix
.text
.globl _start
_start:
    xor r13d, r13d
    cmp qword ptr [rsp], 2
    je open_bar
    cmp qword ptr [rsp], 3
    jne io_error
    mov rax, qword ptr [rsp + 24]
    cmp dword ptr [rax], 0x676e6172
    jne io_error
    cmp word ptr [rax + 4], 0x0065
    jne io_error
    mov r13d, 1
open_bar:
    mov rdi, qword ptr [rsp + 16]
    mov esi, 0x101002
    xor edx, edx
    mov eax, 2
    syscall
    test rax, rax
    js io_error

    mov r8, rax
    xor edi, edi
    mov esi, 0x59000
    mov edx, 3
    mov r10d, 1
    xor r9d, r9d
    mov eax, 9
    syscall
    cmp rax, -4096
    ja io_error
    mov rbx, rax

    cmp dword ptr [rbx + 0x58184], 0x80000000
    jne no_ready
    mov eax, dword ptr [rbx + 0x378c]
    cmp eax, 8192
    jne wrong_size
    shl rax, 20
    sub rax, 65536
    mov r9, rax
    mov r10d, -1
    test r13d, r13d
    jnz range_checks
    sub rsp, 10240
    xor r8d, r8d
next_word:
    call indexed_read
    mov dword ptr [rsp + r8], eax
    add r8d, 4
    add r9, 4
    cmp r8d, 10240
    jne next_word

    mov edi, 1
    mov rsi, rsp
    mov edx, 10240
    mov eax, 1
    syscall
    cmp rax, 10240
    jne io_error

    # Validate the outer record, then bound the IPDS table before reading it.
    # stdout retains the bytes for independent digest comparison.
    cmp dword ptr [rsp], 0x28211407
    jne bad_header
    movzx ecx, word ptr [rsp + 10]
    cmp ecx, 60
    jb bad_header
    cmp ecx, 10240
    ja bad_header
    mov edx, 10
    xor eax, eax
checksum_byte:
    movzx edi, byte ptr [rsp + rdx]
    add eax, edi
    inc edx
    cmp edx, ecx
    jb checksum_byte
    cmp ax, word ptr [rsp + 8]
    jne bad_checksum

    movzx r8d, word ptr [rsp + 12]
    movzx r9d, word ptr [rsp + 16]
    cmp r8d, 60
    jb bad_ipds_bounds
    cmp r9d, 80
    jb bad_ipds_bounds
    lea r10d, [r8 + r9]
    cmp r10d, ecx
    jne bad_ipds_bounds
    mov edx, r8d
    xor eax, eax
ipds_byte:
    movzx edi, byte ptr [rsp + rdx]
    add eax, edi
    inc edx
    cmp edx, r10d
    jb ipds_byte
    cmp ax, word ptr [rsp + 14]
    jne bad_ipds_checksum
    cmp dword ptr [rsp + r8], 0x53445049
    jne bad_header
    cmp word ptr [rsp + r8 + 4], 2
    jne bad_header
    cmp word ptr [rsp + r8 + 6], r9w
    jne bad_header
    xor edi, edi
    jmp exit

range_checks:
    # A supported read followed by one word below and one word above the window.
    call indexed_read
    cmp eax, 0x28211407
    jne range_error
    sub r9, 4
    call indexed_read
    cmp eax, -1
    jne range_error
    add r9, 10244
    call indexed_read
    cmp eax, -1
    jne range_error
    cmp dword ptr [rbx + 8], -1
    jne range_error
    mov edi, 45
    jmp exit

indexed_read:
    mov eax, r9d
    or eax, 0x80000000
    mov dword ptr [rbx], eax
    mov rax, r9
    shr rax, 31
    cmp eax, r10d
    je read_word
    mov dword ptr [rbx + 0x18], eax
    mov r10d, eax
read_word:
    mov eax, dword ptr [rbx + 4]
    ret

no_ready:
    mov edi, 40
    jmp exit
wrong_size:
    mov edi, 41
    jmp exit
io_error:
    mov edi, 42
    jmp exit
bad_checksum:
    mov edi, 43
    jmp exit
bad_header:
    mov edi, 44
    jmp exit
range_error:
    mov edi, 46
    jmp exit
bad_ipds_checksum:
    mov edi, 47
    jmp exit
bad_ipds_bounds:
    mov edi, 48
exit:
    mov eax, 60
    syscall
